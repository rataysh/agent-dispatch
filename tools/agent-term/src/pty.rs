//! The pseudoterminal and the program in it.

use std::fs::File;
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::os::unix::process::CommandExt;
use std::process::{Child, Command, Stdio};

fn check(rc: i32) -> io::Result<()> {
    if rc < 0 { Err(io::Error::last_os_error()) } else { Ok(()) }
}

pub fn resize(master: &File, rows: u16, cols: u16) {
    let ws = libc::winsize { ws_row: rows.max(1), ws_col: cols.max(1), ws_xpixel: 0, ws_ypixel: 0 };
    // SAFETY: the descriptor is open, ws lives through the call.
    unsafe { libc::ioctl(master.as_raw_fd(), libc::TIOCSWINSZ, &ws) };
}

/// The command in a login shell: PATH and settings are the same as in an ordinary terminal window.
pub fn spawn(command: &str, cwd: &str, env: &[(&str, &str)], rows: u16, cols: u16) -> io::Result<(File, Child)> {
    let (mut m, mut s) = (0, 0);
    let null = std::ptr::null_mut();
    // SAFETY: openpty writes two descriptors, OwnedFd owns them from here.
    let (master, slave) = unsafe {
        check(libc::openpty(&mut m, &mut s, null, null.cast(), null.cast()))?;
        (OwnedFd::from_raw_fd(m), OwnedFd::from_raw_fd(s))
    };
    for fd in [&master, &slave] {
        // SAFETY: a flag on our own descriptor; without it the agent would inherit the master and never see the hangup.
        check(unsafe { libc::fcntl(fd.as_raw_fd(), libc::F_SETFD, libc::FD_CLOEXEC) })?;
    }
    let master = File::from(master);
    resize(&master, rows, cols);
    let shell = std::env::var("SHELL").ok().filter(|s| s.starts_with('/')).unwrap_or_else(|| "/bin/sh".into());
    let mut cmd = Command::new(shell);
    cmd.args(["-l", "-i", "-c", command]).current_dir(cwd).envs(env.iter().copied());
    cmd.stdin(Stdio::from(slave.try_clone()?)).stdout(Stdio::from(slave.try_clone()?)).stderr(Stdio::from(slave));
    // SAFETY: between fork and exec — only calls that are allowed there.
    unsafe {
        cmd.pre_exec(|| {
            let mut none: libc::sigset_t = std::mem::zeroed();
            libc::sigemptyset(&mut none);
            libc::pthread_sigmask(libc::SIG_SETMASK, &none, std::ptr::null_mut());
            check(libc::setsid())?;
            check(libc::ioctl(0, libc::TIOCSCTTY as _, 0))
        });
    }
    let child = cmd.spawn()?;
    Ok((master, child))
}
