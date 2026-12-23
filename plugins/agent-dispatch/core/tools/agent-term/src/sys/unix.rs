//! What macOS and Linux do the same way.

use std::fs::{DirBuilder, File, OpenOptions, Permissions};
use std::io::{self, Read};
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt};
use std::os::unix::process::CommandExt;
use std::path::Path;
use std::process::{Child, Command, Stdio};

pub use std::os::unix::net::{UnixListener as Listener, UnixStream as Stream};

/// PATH of the holder; the agent gets its own from the login shell.
pub const PATH: &str = "/usr/bin:/bin:/usr/sbin:/sbin";

fn check(rc: i32) -> io::Result<()> {
    if rc < 0 { Err(io::Error::last_os_error()) } else { Ok(()) }
}

pub fn random(into: &mut [u8]) -> io::Result<()> {
    File::open("/dev/urandom")?.read_exact(into)
}

// --- files and sockets only for their owner

pub fn private_folder(path: &Path) -> io::Result<()> {
    let path: &Path = &path.components().collect::<std::path::PathBuf>(); // "link/" would be looked at behind the link
    if let Ok(meta) = std::fs::symlink_metadata(path) {
        // SAFETY: geteuid only returns a number.
        if !meta.is_dir() || meta.uid() != unsafe { libc::geteuid() } {
            return Err(io::Error::other(format!("{} is a link, not a folder, or somebody else's", path.display())));
        }
    }
    DirBuilder::new().recursive(true).mode(0o700).create(path)?;
    std::fs::set_permissions(path, Permissions::from_mode(0o700))
}

/// Options for writing a file that only its owner reads.
pub fn private_file() -> OpenOptions {
    let mut o = OpenOptions::new();
    o.create(true).mode(0o600);
    o
}

/// false — someone holds the lock. The kernel releases it even after kill -9.
pub fn try_lock(f: &File) -> bool {
    // SAFETY: flock(2) on our own open file.
    unsafe { libc::flock(f.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) == 0 }
}

pub fn listen(path: &str) -> io::Result<Listener> {
    let l = Listener::bind(path)?;
    std::fs::set_permissions(path, Permissions::from_mode(0o600))?;
    Ok(l)
}

// --- the holder process

/// Signals that ask the holder to stop.
pub struct StopSignals(libc::sigset_t);

/// A session of our own: closing the window that started us does not reach here. Call it before any thread starts.
pub fn detach() -> StopSignals {
    // SAFETY: the set is filled before it is used; the signals are awaited by a separate thread.
    unsafe {
        libc::setsid();
        let mut set: libc::sigset_t = std::mem::zeroed();
        libc::sigemptyset(&mut set);
        for s in [libc::SIGTERM, libc::SIGINT, libc::SIGHUP] {
            libc::sigaddset(&mut set, s);
        }
        libc::pthread_sigmask(libc::SIG_BLOCK, &set, std::ptr::null_mut());
        StopSignals(set)
    }
}

impl StopSignals {
    pub fn wait(&self) {
        let mut got = 0;
        // SAFETY: the signal set is blocked in every thread, only this one waits for it.
        unsafe { libc::sigwait(&self.0, &mut got) };
    }
}

/// Let go of the streams of whoever started us.
pub fn release_streams() {
    if let Ok(null) = File::options().read(true).write(true).open("/dev/null") {
        // SAFETY: replacing our own standard streams.
        (0..3).for_each(|fd| unsafe {
            libc::dup2(null.as_raw_fd(), fd);
        });
    }
}

pub fn ask_to_stop(pid: i32) {
    signal(pid, libc::SIGHUP);
    signal(pid, libc::SIGTERM);
}

pub fn kill(pid: i32) {
    signal(pid, libc::SIGKILL);
}

fn signal(pid: i32, sig: i32) {
    if pid > 1 {
        // SAFETY: plain kill(2); the caller has just checked the number against the start time.
        unsafe { libc::kill(pid, sig) };
    }
}

// --- the pseudoterminal and the program in it

pub fn resize(master: &File, rows: u16, cols: u16) {
    let ws = libc::winsize { ws_row: rows.max(1), ws_col: cols.max(1), ws_xpixel: 0, ws_ypixel: 0 };
    // SAFETY: the descriptor is open, ws lives through the call.
    unsafe { libc::ioctl(master.as_raw_fd(), libc::TIOCSWINSZ as _, &ws) };
}

/// The line is written for sh. fish and csh read it differently, so there the person's shell only gives PATH and settings, and sh runs the line.
fn in_shell(shell: &str, command: &str) -> Command {
    let mut cmd = Command::new(shell);
    match Path::new(shell).file_name().and_then(|n| n.to_str()).unwrap_or("") {
        "sh" | "bash" | "zsh" | "dash" | "ksh" => {
            cmd.args(["-l", "-i", "-c", command]);
            return cmd;
        }
        name @ ("csh" | "tcsh") => cmd.arg0(format!("-{name}")).args(["-i", "-c", THROUGH_SH]), // -l works there only alone; the dash in the name means the same
        _ => cmd.args(["-l", "-i", "-c", THROUGH_SH]),
    };
    cmd.env(LINE, command);
    cmd
}

const LINE: &str = "AGENT_TERM_LINE";
const THROUGH_SH: &str = r#"exec /bin/sh -c 'line=$AGENT_TERM_LINE; unset AGENT_TERM_LINE; eval "$line"'"#;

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
    let mut cmd = in_shell(&shell, command);
    cmd.current_dir(cwd).envs(env.iter().copied());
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

// --- the person's window

/// Rows and columns of the window we are in.
pub fn window_size() -> Option<(u16, u16)> {
    // SAFETY: winsize is a plain struct, ioctl fills it.
    let ws = unsafe {
        let mut ws: libc::winsize = std::mem::zeroed();
        libc::ioctl(1, libc::TIOCGWINSZ as _, &mut ws);
        ws
    };
    (ws.ws_row > 0).then_some((ws.ws_row, ws.ws_col))
}

/// Keys go through as they are typed; dropping it brings the old settings back.
pub struct RawKeys(libc::termios);

pub fn raw_keys() -> RawKeys {
    // SAFETY: termios of our own window; the old settings come back in drop.
    unsafe {
        let mut old: libc::termios = std::mem::zeroed();
        libc::tcgetattr(0, &mut old);
        let mut raw = old;
        libc::cfmakeraw(&mut raw);
        libc::tcsetattr(0, libc::TCSANOW, &raw);
        RawKeys(old)
    }
}

impl Drop for RawKeys {
    fn drop(&mut self) {
        // SAFETY: the saved settings are restored.
        unsafe { libc::tcsetattr(0, libc::TCSANOW, &self.0) };
    }
}
