//! Lines that left through the top of a scroll region "from the first line to N": an ordinary terminal puts them into history, vt100 does not.
//! Codex prints the whole conversation above its input box this way.

use crate::screen::Parser;

#[derive(Default)]
struct Seen {
    /// The last line of a region that starts at the first one; None — the whole screen scrolls, or the region does not start at the top.
    bottom: Option<u16>,
    line_feed: bool,
}

impl vte::Perform for Seen {
    fn execute(&mut self, byte: u8) {
        self.line_feed = matches!(byte, b'\n' | 0x0b | 0x0c);
    }

    fn csi_dispatch(&mut self, params: &vte::Params, inter: &[u8], _: bool, c: char) {
        if (inter, c) == (b"!", 'p') {
            self.bottom = None;
        }
        if !inter.is_empty() || c != 'r' {
            return;
        }
        let mut p = params.iter().map(|p| p.first().copied().unwrap_or(0));
        let (top, bottom) = (p.next().unwrap_or(0), p.next().unwrap_or(0));
        self.bottom = (top <= 1 && bottom > 1).then_some(bottom);
    }

    fn esc_dispatch(&mut self, inter: &[u8], _: bool, byte: u8) {
        if inter.is_empty() && byte == b'c' {
            self.bottom = None;
        }
    }
}

#[derive(Default)]
pub struct Feed {
    scan: vte::Parser,
    seen: Seen,
}

impl Feed {
    pub fn process(&mut self, p: &mut Parser, bytes: &[u8]) {
        let mut from = 0;
        for (i, b) in bytes.iter().enumerate() {
            self.seen.line_feed = false;
            self.scan.advance(&mut self.seen, &[*b]);
            let (true, Some(bottom)) = (self.seen.line_feed, self.seen.bottom) else { continue };
            p.process(&bytes[from..i]);
            from = i;
            let ((rows, _), (row, col)) = (p.screen().size(), p.screen().cursor_position());
            if bottom < rows && row + 1 == bottom && !p.screen().alternate_screen() {
                // scroll the whole screen (its top line goes into history) and put back everything below the region
                p.process(format!("\x1b[r\x1b[{rows}H\n\x1b[{bottom}H\x1b[L\x1b[1;{bottom}r\x1b[{bottom};{}H", col + 1).as_bytes());
                from = i + 1;
            }
        }
        p.process(&bytes[from..]);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::screen::{all_lines, lines, parser};

    /// Like Codex: the input box is at the bottom, the conversation is inserted above it.
    #[test]
    fn lines_above_the_input_go_to_history() {
        let (mut p, mut f) = (parser(6, 20), Feed::default());
        f.process(&mut p, b"\x1b[5;1H> pole\r\nniz");
        for i in 1..=30 {
            // byte by byte: a sequence may come in pieces
            for b in format!("\x1b[1;4r\x1b[4;1H\r\nn-{i}\x1b[r").as_bytes() {
                f.process(&mut p, &[*b]);
            }
        }
        assert_eq!(lines(p.screen(), 9), ["n-27", "n-28", "n-29", "n-30", "> pole", "niz"]);
        let all = all_lines(p.screen_mut(), 500).0;
        let want: Vec<String> = (1..=30).map(|i| format!("n-{i}")).collect();
        assert_eq!(all.iter().filter(|l| l.starts_with("n-")).cloned().collect::<Vec<_>>(), want);
    }

    #[test]
    fn region_not_from_the_top_keeps_nothing() {
        let (mut p, mut f) = (parser(6, 20), Feed::default());
        f.process(&mut p, b"shapka\x1b[2;4r\x1b[4;1Ha\nb\nc\nd\ne");
        assert_eq!(lines(p.screen(), 9)[0], "shapka");
        assert_eq!(all_lines(p.screen_mut(), 500).0.len(), 4);
    }
}
