//! What only macOS does this way.

use super::{Row, Stream};
use std::os::fd::AsRawFd;
use std::process::Command;

/// Is the other end of the socket a process of our own user?
pub fn same_user(s: &Stream) -> bool {
    let (mut uid, mut gid) = (0, 0);
    // SAFETY: getpeereid writes into two variables; geteuid cannot fail.
    unsafe { libc::getpeereid(s.as_raw_fd(), &mut uid, &mut gid) == 0 && uid == libc::geteuid() }
}

pub fn processes() -> Vec<Row> {
    let out = Command::new("/bin/ps").args(["-axo", "pid=,ppid=,lstart="]).env("LC_ALL", "C").output();
    let out = out.map(|o| String::from_utf8_lossy(&o.stdout).into_owned()).unwrap_or_default();
    out.lines()
        .filter_map(|l| {
            let mut w = l.split_whitespace();
            let (pid, parent) = (w.next()?.parse().ok()?, w.next()?.parse().ok()?);
            Some((pid, parent, w.collect::<Vec<_>>().join(" ")))
        })
        .collect()
}
