//! The person's window: keys go to the agent, the agent's screen comes here. The past is in the window's scrollback. Ctrl-] detaches, the agent goes on.

use crate::store::{self, fail, Fail};
use crate::sys;
use std::io::{IsTerminal, Read, Write};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

/// Bring the window back to normal: keyboard, mouse, paste, main screen, cursor.
const RESET: &str = "\x1b[<u\x1b[>4;0m\x1b[?1000l\x1b[?1002l\x1b[?1003l\x1b[?1006l\x1b[?1004l\x1b[?2004l\x1b[?1049l\x1b[?25h\x1b[0m\r\n";

fn size() -> [u8; 4] {
    let (r, c) = sys::window_size().unwrap_or((50, 160));
    [(r >> 8) as u8, r as u8, (c >> 8) as u8, c as u8]
}

fn frame(to: &Mutex<sys::Stream>, kind: u8, data: &[u8]) -> bool {
    let mut f = vec![kind];
    f.extend((data.len() as u32).to_be_bytes());
    f.extend(data);
    to.lock().is_ok_and(|mut s| s.write_all(&f).is_ok())
}

/// Ctrl-] as a plain byte or in the extended keyboard protocol that Claude Code turns on.
pub fn detach_at(input: &[u8]) -> Option<usize> {
    let keys: [&[u8]; 2] = [b"\x1d", b"\x1b[93;5u"];
    keys.iter().filter_map(|k| input.windows(k.len()).position(|w| w == *k)).min()
}

pub fn run(handle: &str) -> Result<(), Fail> {
    if !std::io::stdin().is_terminal() || !std::io::stdout().is_terminal() {
        return Err(("no_tty", "attach is for a person in a terminal window; an agent uses terminal read".into()));
    }
    let mut s = store::connect(handle)?;
    let _ = s.set_read_timeout(None);
    let rows = size();
    let hello = serde_json::json!({"op": "attach", "rows": u16::from_be_bytes([rows[0], rows[1]])});
    s.write_all(format!("{hello}\n").as_bytes()).map_err(fail("no_answer"))?;
    let mut screen = s.try_clone().map_err(fail("no_answer"))?;
    let keyboard = sys::raw_keys();
    let to = Arc::new(Mutex::new(s));
    let sizes = to.clone();
    thread::spawn(move || {
        let mut last = [0; 4];
        loop {
            let now = size();
            if now != last && !frame(&sizes, 1, &now) {
                return;
            }
            last = now;
            thread::sleep(Duration::from_millis(250));
        }
    });
    let keys = to.clone();
    thread::spawn(move || {
        let mut buf = [0u8; 4096];
        while let Ok(n @ 1..) = std::io::stdin().read(&mut buf) {
            let stop = detach_at(&buf[..n]);
            if !frame(&keys, 0, &buf[..stop.unwrap_or(n)]) || stop.is_some() {
                break;
            }
        }
        if let Ok(s) = keys.lock() {
            let _ = s.shutdown(std::net::Shutdown::Both);
        }
    });
    let mut out = std::io::stdout();
    let mut buf = [0u8; 16384];
    while let Ok(n @ 1..) = screen.read(&mut buf) {
        let _ = out.write_all(&buf[..n]).and_then(|_| out.flush());
    }
    let _ = out.write_all(RESET.as_bytes()).and_then(|_| out.flush());
    drop(keyboard);
    println!("Detached. Terminal {handle} keeps working unless its program has ended.");
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn finds_detach_key_in_both_layouts() {
        assert_eq!(super::detach_at(b"ab\x1d"), Some(2));
        assert_eq!(super::detach_at(b"\x1b[93;5u"), Some(0));
        assert_eq!(super::detach_at("größe]".as_bytes()), None);
    }
}
