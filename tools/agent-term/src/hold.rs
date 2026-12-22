//! The holder: one process per terminal. If it crashes, only its own terminal is lost.

use crate::region::Feed;
use crate::screen::{all_lines, lines, parser, past_for_window, resize, typed, Parser};
use crate::state::Agent;
use crate::store::{fail, Fail};
use crate::{now_ms, procs, pty, store};
use serde_json::{json, Value};
use std::fs::File;
use std::io::{BufRead, BufReader, Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::fs::PermissionsExt;
use std::os::unix::net::{UnixListener, UnixStream};
use std::sync::mpsc::{sync_channel, Receiver, SyncSender};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread;
use std::time::Duration;

const ROWS: u16 = 50;
const COLS: u16 = 160;
const MAX_REQUEST: u64 = 4 << 20;
const GRACE: Duration = Duration::from_secs(5);
/// Enter goes apart from the paste: glued together, Claude Code takes it for a line break.
const BEFORE_ENTER: Duration = Duration::from_millis(150);

type Job = Vec<(Vec<u8>, Duration)>; // bytes and the pause after them; one job does not mix with another

struct Live {
    parser: Parser,
    feed: Feed,
    agent: Agent,
    viewers: Vec<(u64, SyncSender<Vec<u8>>)>,
    next_viewer: u64,
    exit: Option<i32>,
    last_output: u64,
}

struct Holder {
    handle: String,
    meta: Value,
    child: procs::Proc,
    master: File,
    input: SyncSender<Job>,
    live: Mutex<Live>,
}

pub fn run(handle: &str, order: &Value) -> Result<(), Fail> {
    // SAFETY: a session of our own: closing the window that started us does not reach here. Signals are awaited by a separate thread.
    let signals = unsafe {
        libc::setsid();
        let mut set: libc::sigset_t = std::mem::zeroed();
        libc::sigemptyset(&mut set);
        [libc::SIGTERM, libc::SIGINT, libc::SIGHUP].iter().for_each(|s| {
            libc::sigaddset(&mut set, *s);
        });
        libc::pthread_sigmask(libc::SIG_BLOCK, &set, std::ptr::null_mut());
        set
    };
    let lock = store::lock(handle).ok_or(("busy", format!("{handle} is already in use")))?;
    let dir = store::enter()?;
    let me = std::env::current_exe().map_err(fail("spawn"))?;
    let field = |k: &str| order[k].as_str().unwrap_or("").to_string();
    let env = [
        ("TERM", "xterm-256color"), ("COLORTERM", "truecolor"), ("AGENT_TERM_HANDLE", handle),
        ("AGENT_TERM_DIR", dir.to_str().unwrap_or("")), ("AGENT_TERM_BIN", me.to_str().unwrap_or("")),
    ];
    let (master, mut child) = pty::spawn(&field("command"), &field("cwd"), &env, ROWS, COLS).map_err(fail("spawn"))?;
    let pid = child.id() as i32;
    let start = procs::started(pid);
    let meta = json!({
        "handle": handle, "paneKey": handle, "title": field("title"), "worktreePath": field("cwd"),
        "worktreeId": format!("own::{}", field("cwd")), "pid": std::process::id(), "childPid": pid, "childStart": start, "createdAt": now_ms(),
    });
    let listener = UnixListener::bind(format!("{handle}.sock")).map_err(fail("socket"))?;
    std::fs::set_permissions(format!("{handle}.sock"), std::fs::Permissions::from_mode(0o600)).map_err(fail("socket"))?;
    store::write_meta(handle, &meta).map_err(fail("state_dir"))?;

    let (input, jobs) = sync_channel::<Job>(64);
    let (reader, writer) = (master.try_clone().map_err(fail("spawn"))?, master.try_clone().map_err(fail("spawn"))?);
    let live = Live { parser: parser(ROWS, COLS), feed: Feed::default(), agent: Agent::default(), viewers: vec![], next_viewer: 0, exit: None, last_output: 0 };
    let h = Arc::new(Holder { handle: handle.into(), meta, child: (pid, start), master, input, live: Mutex::new(live) });
    thread::spawn(move || write_jobs(writer, jobs));
    let r = h.clone();
    thread::spawn(move || r.read_output(reader));
    let w = h.clone();
    thread::spawn(move || {
        let code = child.wait().ok().and_then(|s| s.code()).unwrap_or(-1);
        thread::sleep(Duration::from_millis(100)); // let the last lines reach the screen
        let mut live = w.live();
        live.exit = Some(code);
        live.viewers.clear();
    });
    let s = h.clone();
    thread::spawn(move || {
        let mut got = 0;
        // SAFETY: the signal set is blocked in every thread, only this one waits for it.
        unsafe { libc::sigwait(&signals, &mut got) };
        s.close();
        std::process::exit(0);
    });
    ready();
    for stream in listener.incoming().flatten() {
        let h = h.clone();
        thread::spawn(move || h.serve(stream));
    }
    drop(lock);
    Ok(())
}

/// Say "ready" to whoever started us and let go of their streams.
fn ready() {
    println!("{{}}");
    let _ = std::io::stdout().flush();
    if let Ok(null) = File::options().read(true).write(true).open("/dev/null") {
        // SAFETY: replacing our own standard streams.
        (0..3).for_each(|fd| unsafe {
            libc::dup2(null.as_raw_fd(), fd);
        });
    }
}

fn write_jobs(mut to: File, jobs: Receiver<Job>) {
    for (bytes, pause) in jobs.iter().flatten() {
        let _ = to.write_all(&bytes);
        thread::sleep(pause);
    }
}

fn same_user(s: &UnixStream) -> bool {
    let (mut uid, mut gid) = (0, 0);
    // SAFETY: getpeereid writes into two variables; geteuid cannot fail.
    unsafe { libc::getpeereid(s.as_raw_fd(), &mut uid, &mut gid) == 0 && uid == libc::geteuid() }
}

impl Holder {
    fn live(&self) -> MutexGuard<'_, Live> {
        self.live.lock().unwrap_or_else(|e| e.into_inner())
    }

    fn read_output(&self, mut from: File) {
        let mut buf = [0u8; 16384];
        while let Ok(n @ 1..) = from.read(&mut buf) {
            let mut live = self.live();
            live.last_output = now_ms();
            let drawn = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                let Live { parser, feed, .. } = &mut *live;
                feed.process(parser, &buf[..n]);
            }));
            if drawn.is_err() {
                // a failure in screen parsing does not stop the reading: the agent would hang on its output
                let (rows, cols) = live.parser.screen().size();
                live.parser = parser(rows, cols);
                live.feed = Feed::default();
            }
            let replies = std::mem::take(&mut live.parser.callbacks_mut().out);
            for report in std::mem::take(&mut live.parser.callbacks_mut().reports) {
                live.agent.report(&report, now_ms());
            }
            // a person is attached — their terminal answers; a viewer that lags behind is detached, it does not hold the agent back
            if live.viewers.is_empty() && !replies.is_empty() {
                let _ = self.input.try_send(vec![(replies, Duration::ZERO)]);
            }
            live.viewers.retain(|(_, v)| v.try_send(buf[..n].to_vec()).is_ok());
        }
    }

    fn serve(&self, stream: UnixStream) {
        if !same_user(&stream) {
            return;
        }
        let Ok(mut out) = stream.try_clone() else { return };
        let mut from = BufReader::new(stream);
        let mut line = String::new();
        if from.by_ref().take(MAX_REQUEST).read_line(&mut line).is_err() {
            return;
        }
        let req: Value = serde_json::from_str(&line).unwrap_or_default();
        let op = req["op"].as_str().unwrap_or("");
        if op == "attach" {
            return self.attach(from, out, req["rows"].as_u64().map_or(ROWS, |r| r.min(1000) as u16));
        }
        let reply = match op {
            "info" => self.info(),
            "read" => self.read(req["limit"].as_u64().unwrap_or(120) as usize, req["screen"] == true),
            "send" => self.send(req["text"].as_str().unwrap_or(""), req["enter"] == true),
            "hook" => {
                self.live().agent.apply(&req["event"], now_ms());
                json!({})
            }
            "close" => self.close(),
            _ => json!({"error": "unknown operation"}),
        };
        let _ = out.write_all(format!("{reply}\n").as_bytes());
        if op == "close" {
            std::process::exit(0);
        }
    }

    fn info(&self) -> Value {
        let live = self.live();
        let mut v = self.meta.clone();
        let running = live.exit.is_none();
        v["connected"] = running.into();
        v["writable"] = running.into();
        v["verdict"] = if running { "running" } else { "exited" }.into();
        v["exitCode"] = live.exit.into();
        v["lastOutputAt"] = live.last_output.into();
        v["viewers"] = live.viewers.len().into();
        if running {
            v["agent"] = json!({
                "agent": live.agent.state.map(|_| live.agent.name.as_str()), "state": live.agent.state.unwrap_or("unknown"),
                "lastAssistantMessage": live.agent.message, "updatedAt": live.agent.updated,
            });
        }
        v
    }

    fn read(&self, limit: usize, only_screen: bool) -> Value {
        let mut live = self.live();
        let (tail, more) = if only_screen { (lines(live.parser.screen(), limit), false) } else { all_lines(live.parser.screen_mut(), limit) };
        json!({"handle": self.handle, "status": if live.exit.is_none() { "running" } else { "exited" }, "source": if only_screen { "screen" } else { "history" },
               "returnedLineCount": tail.len(), "tail": tail, "truncated": more, "nextCursor": null})
    }

    fn send(&self, text: &str, enter: bool) -> Value {
        let live = self.live();
        if live.exit.is_some() {
            return json!({"error": "the program in the terminal has ended"});
        }
        let mut job = vec![(typed(text, enter, live.parser.screen().bracketed_paste()), Duration::ZERO)];
        if enter {
            job[0].1 = if text.is_empty() { Duration::ZERO } else { BEFORE_ENTER };
            job.push((b"\r".to_vec(), Duration::ZERO));
        }
        match self.input.try_send(job) {
            Ok(()) => json!({"accepted": true}),
            Err(_) => json!({"error": "the program does not read its input, the queue is full"}),
        }
    }

    fn close(&self) -> Value {
        let running = self.live().exit.is_none();
        let clean = !running || procs::stop_tree(self.child.clone(), GRACE);
        store::log(&format!("{}: closed{}", self.handle, if clean { "" } else { ", but some processes stayed" }));
        store::forget(&self.handle);
        if clean { json!({"closed": true}) } else { json!({"error": "the terminal is closed, but some processes did not stop"}) }
    }

    /// A person watches and types: first the past (into the scrollback of their window) and the current screen, then the stream as is.
    fn attach(&self, mut from: BufReader<UnixStream>, mut out: UnixStream, window_rows: u16) {
        let (send, chunks) = sync_channel::<Vec<u8>>(1024);
        let id = {
            let mut live = self.live();
            let screen = live.parser.screen_mut();
            let mut first = if screen.alternate_screen() { b"\x1b[?1049h".to_vec() } else { past_for_window(screen, window_rows) };
            first.extend(screen.state_formatted());
            let _ = send.try_send(first);
            let id = live.next_viewer;
            live.next_viewer += 1;
            if live.exit.is_none() {
                live.viewers.push((id, send));
            }
            id
        };
        thread::spawn(move || {
            for c in chunks {
                if out.write_all(&c).is_err() {
                    break;
                }
            }
            let _ = out.shutdown(std::net::Shutdown::Both);
        });
        // a frame: kind (0 — input, 1 — size), length, data
        let mut head = [0u8; 5];
        while from.read_exact(&mut head).is_ok() {
            let len = u32::from_be_bytes([head[1], head[2], head[3], head[4]]) as usize;
            let mut data = vec![0; len.min(MAX_REQUEST as usize)];
            if from.read_exact(&mut data).is_err() {
                break;
            }
            match head[0] {
                0 => drop(self.input.send(vec![(data, Duration::ZERO)])),
                1 if len == 4 => {
                    let (rows, cols) = (u16::from_be_bytes([data[0], data[1]]).max(2), u16::from_be_bytes([data[2], data[3]]).max(2));
                    let mut live = self.live();
                    resize(&mut live.parser, rows, cols);
                    live.feed = Feed::default(); // a new screen has no scroll region
                    drop(live);
                    pty::resize(&self.master, rows - 1, cols); // a change of size makes the program redraw
                    pty::resize(&self.master, rows, cols);
                }
                _ => break,
            }
        }
        self.live().viewers.retain(|v| v.0 != id);
    }
}
