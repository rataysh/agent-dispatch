//! What only Linux does this way.

use super::{Row, Stream};
use std::fs;
use std::os::fd::AsRawFd;

/// Is the other end of the socket a process of our own user?
pub fn same_user(s: &Stream) -> bool {
    let mut peer = libc::ucred { pid: 0, uid: 0, gid: 0 };
    let size = std::mem::size_of::<libc::ucred>() as libc::socklen_t;
    let mut got = size;
    // SAFETY: the kernel writes at most `got` bytes into `peer`; geteuid cannot fail.
    unsafe {
        let rc = libc::getsockopt(s.as_raw_fd(), libc::SOL_SOCKET, libc::SO_PEERCRED, (&mut peer as *mut libc::ucred).cast(), &mut got);
        rc == 0 && got == size && peer.uid == libc::geteuid()
    }
}

/// From /proc, not from ps: ps computes the start time anew at every call and may differ by a second, then the process would look like
/// another one. The kernel counts it from the boot, so the boot is a part of it.
pub fn processes() -> Vec<Row> {
    let boot = fs::read_to_string("/proc/sys/kernel/random/boot_id").unwrap_or_default();
    let numbers = fs::read_dir("/proc").into_iter().flatten().flatten().filter_map(|e| e.file_name().to_str()?.parse::<i32>().ok());
    numbers.filter_map(|pid| row(&String::from_utf8_lossy(&fs::read(format!("/proc/{pid}/stat")).ok()?), boot.trim())).collect()
}

/// "7 (a name) S 1 …": the name may hold spaces and brackets, so the fields are counted from the last bracket.
/// A zombie has already ended and only waits for its parent.
fn row(stat: &str, boot: &str) -> Option<Row> {
    let (head, tail) = stat.rsplit_once(')')?;
    let fields: Vec<&str> = tail.split_whitespace().collect();
    if matches!(*fields.first()?, "Z" | "X") {
        return None;
    }
    Some((head.split_whitespace().next()?.parse().ok()?, fields.get(1)?.parse().ok()?, format!("{}@{boot}", fields.get(19)?)))
}

#[cfg(test)]
mod tests {
    #[test]
    fn reads_the_kernel_line_with_any_name() {
        let line = |state: &str| format!("7 (a) b (c)) {state} 1 7 7 0 -1 4194560 1 2 3 4 5 6 7 8 20 0 1 0 98765 1000 20");
        assert_eq!(super::row(&line("S"), "boot"), Some((7, 1, "98765@boot".into())));
        assert_eq!(super::row(&line("Z"), "boot"), None);
        assert_eq!(super::row("", "boot"), None);
        let me = std::process::id() as i32;
        assert!(super::processes().iter().any(|p| p.0 == me && !p.2.starts_with('@')));
    }
}
