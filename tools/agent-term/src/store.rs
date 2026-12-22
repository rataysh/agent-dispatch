//! The folder of terminals: each has `<handle>.json` (who it is), `.lock` (held by a living holder), `.sock` (talking to it).

use crate::procs;
use serde_json::{json, Value};
use std::fs::{self, File, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt};
use std::os::unix::net::UnixStream;
use std::path::PathBuf;
use std::time::Duration;

pub const PREFIX: &str = "own_";
const GRACE: Duration = Duration::from_secs(3);

/// An error for the caller: code and text.
pub type Fail = (&'static str, String);

pub fn fail(code: &'static str) -> impl Fn(std::io::Error) -> Fail {
    move |e| (code, e.to_string())
}

/// The folder is for its owner only. The process moves into it: the system limits a socket path to about a hundred bytes.
pub fn enter() -> Result<PathBuf, Fail> {
    let dir = match std::env::var_os("AGENT_TERM_DIR") {
        Some(d) => PathBuf::from(d),
        None => PathBuf::from(std::env::var_os("HOME").ok_or(("no_home", "HOME is not set".to_string()))?).join(".local/state/agent-term"),
    };
    fs::DirBuilder::new().recursive(true).mode(0o700).create(&dir).map_err(fail("state_dir"))?;
    fs::set_permissions(&dir, fs::Permissions::from_mode(0o700)).map_err(fail("state_dir"))?;
    std::env::set_current_dir(&dir).map_err(fail("state_dir"))?;
    std::env::current_dir().map_err(fail("state_dir"))
}

pub fn valid(handle: &str) -> bool {
    handle.strip_prefix(PREFIX).is_some_and(|x| !x.is_empty() && x.bytes().all(|b| b.is_ascii_alphanumeric()))
}

/// The holder's lock; None — taken, so the holder is alive. The kernel releases it even after kill -9.
pub fn lock(handle: &str) -> Option<File> {
    let f = OpenOptions::new().create(true).truncate(false).write(true).mode(0o600).open(format!("{handle}.lock")).ok()?;
    // SAFETY: flock(2) on our own open file.
    (unsafe { libc::flock(f.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } == 0).then_some(f)
}

pub fn write_meta(handle: &str, meta: &Value) -> std::io::Result<()> {
    let tmp = format!("{handle}.tmp");
    let mut f = OpenOptions::new().create(true).truncate(true).write(true).mode(0o600).open(&tmp)?;
    f.write_all(meta.to_string().as_bytes())?;
    fs::rename(tmp, format!("{handle}.json"))
}

/// The lock is removed last: while it exists, nobody takes the files for abandoned ones.
pub fn forget(handle: &str) {
    for ext in ["json", "sock", "tmp", "lock"] {
        let _ = fs::remove_file(format!("{handle}.{ext}"));
    }
}

pub fn handles() -> Vec<String> {
    let names = fs::read_dir(".").into_iter().flatten().flatten().filter_map(|e| e.file_name().into_string().ok());
    let mut out: Vec<String> = names.filter_map(|n| n.strip_suffix(".json").filter(|h| valid(h)).map(String::from)).collect();
    out.sort();
    out
}

pub fn log(line: &str) {
    if let Ok(mut f) = OpenOptions::new().create(true).append(true).mode(0o600).open("agent-term.log") {
        let _ = writeln!(f, "{} {line}", crate::now_ms());
    }
}

/// The holder crashed: its agent must not stay an orphan. true — the terminal is gone.
pub fn reap_if_dead(handle: &str) -> bool {
    let Ok(meta) = fs::read_to_string(format!("{handle}.json")) else { return true };
    let Some(_held) = lock(handle) else { return false };
    let meta: Value = serde_json::from_str(&meta).unwrap_or_default();
    let (pid, start) = (meta["childPid"].as_i64().unwrap_or(0) as i32, meta["childStart"].as_str().unwrap_or(""));
    let clean = pid <= 1 || start.is_empty() || procs::stop_tree((pid, start.into()), GRACE);
    log(&format!("{handle}: the holder crashed, the agent's processes were {}", if clean { "stopped" } else { "NOT stopped" }));
    forget(handle);
    true
}

pub fn connect(handle: &str) -> Result<UnixStream, Fail> {
    let gone = || ("terminal_not_found", format!("terminal not found: {handle}"));
    if !valid(handle) || reap_if_dead(handle) {
        return Err(gone());
    }
    let s = UnixStream::connect(format!("{handle}.sock")).map_err(fail("no_answer"))?;
    let _ = s.set_read_timeout(Some(Duration::from_secs(15)));
    let _ = s.set_write_timeout(Some(Duration::from_secs(5)));
    Ok(s)
}

pub fn ask(handle: &str, request: &Value) -> Result<Value, Fail> {
    let mut s = connect(handle)?;
    s.write_all(format!("{request}\n").as_bytes()).map_err(fail("no_answer"))?;
    let mut line = String::new();
    BufReader::new(s).read_line(&mut line).map_err(fail("no_answer"))?;
    let reply: Value = serde_json::from_str(&line).map_err(|_| ("no_answer", "the holder did not answer".to_string()))?;
    match reply["error"].as_str() {
        Some(e) => Err(("refused", e.to_string())),
        None => Ok(reply),
    }
}

/// All terminals. A holder that is alive but silent gives the line from its file with verdict: unresponsive, it does not vanish.
pub fn list() -> Vec<Value> {
    let mut out = Vec::new();
    for h in handles() {
        match ask(&h, &json!({"op": "info"})) {
            Ok(v) => out.push(v),
            Err(("terminal_not_found", _)) => {}
            Err((_, why)) => {
                let meta = fs::read_to_string(format!("{h}.json")).ok().and_then(|t| serde_json::from_str::<Value>(&t).ok());
                if let Some(mut m) = meta {
                    m["verdict"] = "unresponsive".into();
                    m["error"] = why.into();
                    out.push(m);
                }
            }
        }
    }
    out
}
