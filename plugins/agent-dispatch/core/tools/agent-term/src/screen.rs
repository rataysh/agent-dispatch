//! The terminal's screen, and answers to the program's queries while no person is attached.

use vt100::Screen;

/// Past lines per terminal. A screen cell is 32 bytes: at a width of 160 this is at most ≈ 10 MB, then old lines are pushed out.
pub const HISTORY: usize = 2000;

/// Collects the answers: a program (Codex, for one) waits for the cursor position and does not start without it.
#[derive(Default)]
pub struct Replies {
    pub out: Vec<u8>,
    /// What the program said about itself (OSC 7501), not yet parsed.
    pub reports: Vec<String>,
}

impl vt100::Callbacks for Replies {
    fn unhandled_osc(&mut self, _: &mut Screen, params: &[&[u8]]) {
        match params {
            [b"7501", b"?"] => self.out.extend(crate::status::REPLY),
            [b"7501", body] => self.reports.push(String::from_utf8_lossy(body).into_owned()),
            _ => {}
        }
    }

    fn unhandled_csi(&mut self, screen: &mut vt100::Screen, i1: Option<u8>, _: Option<u8>, params: &[&[u16]], c: char) {
        let first = params.first().and_then(|p| p.first()).copied().unwrap_or(0);
        match (i1, c, first) {
            (None, 'n', 5) => self.out.extend(b"\x1b[0n"),
            (None, 'n', 6) => {
                let (row, col) = screen.cursor_position();
                self.out.extend(format!("\x1b[{};{}R", row + 1, col + 1).bytes());
            }
            (None, 'c', 0) => self.out.extend(b"\x1b[?62;22c"),
            (None, 'J', 3) => forget_past(screen),
            (Some(b'>'), 'c', 0) => self.out.extend(b"\x1b[>0;1;0c"),
            _ => {}
        }
    }
}

pub type Parser = vt100::Parser<Replies>;

pub fn parser(rows: u16, cols: u16) -> Parser {
    vt100::Parser::new_with_callbacks(rows, cols, HISTORY, Replies::default())
}

/// The program erased the scrollback to print everything again: without this the history would double.
fn forget_past(screen: &mut Screen) {
    if !screen.alternate_screen() {
        let (rows, cols) = screen.size();
        let mut fresh = vt100::Parser::new(rows, cols, HISTORY);
        fresh.process(&screen.state_formatted());
        *screen = fresh.screen().clone();
    }
}

/// The last `limit` lines that left through the top, in order. A full-screen program has none: it scrolls by itself.
fn past<T>(screen: &mut Screen, limit: usize, rows: impl Fn(&Screen) -> Vec<T>) -> Vec<T> {
    screen.set_scrollback(usize::MAX);
    let mut left = screen.scrollback().min(limit);
    let mut out = Vec::with_capacity(left);
    while left > 0 {
        screen.set_scrollback(left);
        let before = out.len();
        out.extend(rows(screen).into_iter().take(left));
        left -= out.len() - before;
    }
    screen.set_scrollback(0);
    out
}

fn plain(screen: &Screen) -> Vec<String> {
    screen.rows(0, screen.size().1).map(|r| r.trim_end().to_string()).collect()
}

/// The history with colours for the person's window: printed before the screen, it goes into the scrollback of their terminal.
pub fn past_for_window(screen: &mut Screen, window_rows: u16) -> Vec<u8> {
    let rows = past(screen, HISTORY, |s| s.rows_formatted(0, s.size().1).collect());
    if rows.is_empty() {
        return vec![];
    }
    let mut out: Vec<u8> = rows.into_iter().flat_map(|r| [r, b"\x1b[m\r\n".to_vec()].concat()).collect();
    out.extend(b"\r\n".repeat(usize::from(window_rows).saturating_sub(1)));
    out
}

/// The history and the screen together, at most the last `limit` lines; true — there was something before them.
pub fn all_lines(screen: &mut Screen, limit: usize) -> (Vec<String>, bool) {
    let shown = lines(screen, usize::MAX);
    let mut out = past(screen, limit.saturating_sub(shown.len()).saturating_add(1), plain);
    out.extend(shown);
    let extra = out.len().saturating_sub(limit);
    (out.split_off(extra), extra > 0)
}

/// Lines with colour and the sign "continues on the next one".
fn painted(screen: &Screen) -> Vec<(Vec<u8>, bool)> {
    let (_, cols) = screen.size();
    let wrapped = |i: usize| u16::try_from(i).is_ok_and(|i| screen.row_wrapped(i));
    screen.rows_formatted(0, cols).enumerate().map(|(i, r)| (r, wrapped(i))).collect()
}

fn print<'a>(to: &mut vt100::Parser, rows: impl Iterator<Item = &'a (Vec<u8>, bool)>) {
    let mut first = true;
    let mut joined = false;
    for (row, wrapped) in rows {
        if !first && !joined {
            to.process(b"\r\n");
        }
        to.process(b"\x1b[m");
        to.process(row);
        (first, joined) = (false, *wrapped);
    }
}

/// A new window size. Long lines wrap, extra ones go into history, as in an ordinary terminal: programs count on it
/// when they redraw. The library itself would just cut the edges. A full-screen program draws everything again.
pub fn resize(p: &mut Parser, rows: u16, cols: u16) {
    let screen = p.screen_mut();
    if screen.size() == (rows, cols) || screen.alternate_screen() {
        return screen.set_size(rows, cols);
    }
    let ((old_rows, old_cols), (row, col)) = (screen.size(), screen.cursor_position());
    let mut all = past(screen, HISTORY, painted);
    let top = all.len();
    let used = lines(screen, usize::MAX).len().max(usize::from(row) + 1);
    all.extend(painted(screen).into_iter().take(used));
    // how far the cursor is above the last line is counted on a sheet where nothing scrolls
    let tall = u32::from(old_rows) * (u32::from(old_cols / cols) + 2);
    let mut sheet = vt100::Parser::new(tall.min(u16::MAX.into()) as u16, cols, 0);
    let cursor_row = top + usize::from(row);
    print(&mut sheet, all[top..=cursor_row].iter());
    sheet.process(b"\r");
    let long = lines(screen, usize::MAX).get(usize::from(row)).map_or(0, |l| l.chars().count() as u16);
    let (tail, at) = (long.max(1).saturating_sub(1) / cols, col / cols);
    let cursor = sheet.screen().cursor_position().0.saturating_sub(tail) + at.min(tail);
    let mut sheet_end = vt100::Parser::new(tall.min(u16::MAX.into()) as u16, cols, 0);
    print(&mut sheet_end, all[top..].iter());
    let below = sheet_end.screen().cursor_position().0.saturating_sub(cursor);

    let mut fresh = vt100::Parser::new(rows, cols, HISTORY);
    print(&mut fresh, all.iter());
    let to = fresh.screen().cursor_position().0.saturating_sub(below);
    fresh.process(&screen.input_mode_formatted());
    fresh.process(&screen.attributes_formatted());
    let hidden = if screen.hide_cursor() { "\x1b[?25l" } else { "" };
    fresh.process(format!("\x1b[{};{}H{hidden}", to + 1, col % cols + 1).as_bytes());
    *screen = fresh.screen().clone();
}

/// The lines of the screen without the empty tail, at most the last `limit`.
pub fn lines(screen: &Screen, limit: usize) -> Vec<String> {
    let mut rows = plain(screen);
    while rows.last().is_some_and(String::is_empty) {
        rows.pop();
    }
    rows.split_off(rows.len().saturating_sub(limit))
}

/// Bytes for input. A paste in bracketed paste mode: line breaks do not send the text before Enter,
/// and control bytes do not escape from the paste. Without Enter — as is: this is how Escape is sent; a message with Enter never has control bytes.
pub fn typed(text: &str, enter: bool, bracketed: bool) -> Vec<u8> {
    if !enter || text.is_empty() {
        return text.as_bytes().to_vec();
    }
    let safe: String = text.chars().filter(|c| !c.is_control() || matches!(c, '\n' | '\t')).collect();
    if bracketed { format!("\x1b[200~{safe}\x1b[201~").into_bytes() } else { safe.into_bytes() }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn answers_cursor_and_device_queries() {
        let mut p = parser(10, 40);
        p.process(b"abc\x1b[6n\x1b[c");
        assert_eq!(p.callbacks().out, b"\x1b[1;4R\x1b[?62;22c");
    }

    #[test]
    fn screen_is_what_is_drawn_not_the_stream() {
        let mut p = parser(5, 40);
        p.process("één\r\ntwee\x1b[2K\rtrês".as_bytes());
        assert_eq!(lines(p.screen(), 60), ["één", "três"]);
        assert_eq!(lines(p.screen(), 1), ["três"]);
    }

    fn numbered(rows: u16, cols: u16, n: usize) -> Parser {
        let mut p = parser(rows, cols);
        (1..=n).for_each(|i| p.process(format!("\x1b[31mlínea {i}\x1b[m\r\n").as_bytes()));
        p
    }

    #[test]
    fn past_is_read_in_order_and_has_a_ceiling() {
        let mut p = numbered(5, 40, 30);
        let (all, more) = all_lines(p.screen_mut(), 500);
        assert_eq!((all.len(), all[0].as_str(), all[29].as_str(), more), (30, "línea 1", "línea 30", false));
        assert_eq!(all_lines(p.screen_mut(), 12), (all[18..].to_vec(), true));
        assert_eq!(all_lines(p.screen_mut(), 2), (all[28..].to_vec(), true));
        assert_eq!(lines(p.screen(), 60).len(), 4); // the screen stayed a screen
        let mut p = numbered(5, 40, HISTORY + 500);
        assert_eq!(all_lines(p.screen_mut(), usize::MAX).0.len(), HISTORY + 4);
    }

    #[test]
    fn window_gets_the_past_in_its_scrollback() {
        let mut p = numbered(5, 40, 30);
        p.screen_mut().set_size(8, 60); // the window is not the size of the lines in the history
        let mut window = parser(8, 60);
        window.process(&past_for_window(p.screen_mut(), 8));
        window.process(&p.screen().state_formatted());
        assert_eq!(all_lines(window.screen_mut(), 500), all_lines(p.screen_mut(), 500));
    }

    #[test]
    fn smaller_window_keeps_the_last_lines() {
        let mut p = numbered(10, 40, 30);
        p.process("naïf".as_bytes());
        resize(&mut p, 4, 40);
        assert_eq!(lines(p.screen(), 60), ["línea 28", "línea 29", "línea 30", "naïf"]);
        assert_eq!((p.screen().cursor_position(), all_lines(p.screen_mut(), 500).0.len()), ((3, 4), 31));
    }

    #[test]
    fn program_status_is_answered_and_collected() {
        let mut p = parser(4, 20);
        p.process(b"\x1b]7501;?\x1b\\\x1b]7501;state=working:app=codex\x07");
        assert_eq!(p.callbacks().out, crate::status::REPLY);
        assert_eq!(p.callbacks().reports, ["state=working:app=codex"]);
    }

    #[test]
    fn smallest_window_is_survived() {
        let mut p = numbered(4, 20, 10);
        p.process("漢字".as_bytes());
        resize(&mut p, 2, 2);
        assert_eq!(p.screen().size(), (2, 2));
    }

    #[test]
    fn narrow_window_wraps_long_lines_and_wide_one_joins_them() {
        let mut p = numbered(8, 40, 20);
        let bar = "─".repeat(40);
        p.process(format!("\x1b[?2004h{bar}\r\n> naïf\r\n{bar}\r\ngröße\x1b[2A\x1b[7G").as_bytes());
        resize(&mut p, 8, 25);
        assert!(p.screen().bracketed_paste());
        let shown = lines(p.screen(), 60);
        assert_eq!(shown[2..], [&"─".repeat(25), &"─".repeat(15), "> naïf", &"─".repeat(25), &"─".repeat(15), "größe"]);
        assert_eq!(p.screen().cursor_position(), (4, 6));
        resize(&mut p, 8, 40);
        assert_eq!(lines(p.screen(), 4), [bar.as_str(), "> naïf", bar.as_str(), "größe"]);
        assert_eq!(all_lines(p.screen_mut(), 500).0.len(), 24);
        let row = p.screen().cursor_position().0;
        assert_eq!(lines(p.screen(), 60)[usize::from(row)], "> naïf");
    }

    #[test]
    fn reprint_after_erased_scrollback_does_not_double() {
        let mut p = numbered(5, 40, 30);
        p.process("\x1b[2J\x1b[3J\x1b[Hdéjà".as_bytes());
        assert_eq!(all_lines(p.screen_mut(), 500).0, ["déjà"]);
    }

    #[test]
    fn full_screen_program_does_not_mix_with_the_past() {
        let mut p = numbered(5, 40, 30);
        p.process("\x1b[?1049h\x1b[Hfenêtre".as_bytes());
        assert_eq!(all_lines(p.screen_mut(), 500).0, ["fenêtre"]);
        p.process(b"\x1b[?1049l");
        assert_eq!(all_lines(p.screen_mut(), 500).0.len(), 30);
    }

    #[test]
    fn paste_cannot_escape() {
        assert_eq!(typed("a\nb\x1b[201~", true, true), b"\x1b[200~a\nb[201~\x1b[201~");
        assert_eq!(typed("\x1b", false, true), b"\x1b");
        assert_eq!(typed("ls", true, false), b"ls");
        assert_eq!(typed("l\x1b[A\x03s", true, false), b"l[As");
    }
}
