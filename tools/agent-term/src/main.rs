//! agent-term — a holder of terminals for agents: the commands the dispatcher uses, answers in JSON.

mod attach;
mod hold;
mod procs;
mod region;
mod screen;
mod state;
mod status;
mod store;
mod sys;

use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Read, Write};
use std::process::{Command, Stdio};
use store::{fail, Fail};

const HELP: &str = "agent-term — terminals for agents, without a window

  agent-term list                                       who is running and what it is doing
  agent-term attach <handle>                            watch, scroll back and type; Ctrl-] detaches
  agent-term terminal create --worktree path:<folder> --command <line> [--title <name>]
  agent-term terminal list
  agent-term terminal send --terminal <handle> [--text <text>] [--enter]
  agent-term terminal read --terminal <handle> [--limit <lines>] [--screen]   with the past; --screen — the screen only
  agent-term terminal close --terminal <handle>
  agent-term agent list                                 states: working, waiting, done, unknown
  agent-term hook                                       a Claude Code hook event from stdin

The terminal and agent commands answer in JSON. Folder of terminals: AGENT_TERM_DIR or ~/.local/state/agent-term.";

/// The agent gets nothing else from the caller's environment: it holds passes to someone else's terminal and Claude session.
const KEEP: [&str; 7] = ["HOME", "USER", "LOGNAME", "SHELL", "LANG", "TMPDIR", "SSH_AUTH_SOCK"];
const FLAGS: [&str; 5] = ["--json", "--enter", "--screen", "--tab", "--focus"];

pub fn now_ms() -> u64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_millis() as u64)
}

/// Words and options; the value of an option is taken as is, even when it looks like an option.
fn parse(args: &[String]) -> Result<(Vec<&str>, HashMap<&str, &str>), Fail> {
    let (mut words, mut opts) = (vec![], HashMap::new());
    let mut it = args.iter().map(String::as_str);
    while let Some(a) = it.next() {
        if FLAGS.contains(&a) {
            opts.insert(a, "");
        } else if a.starts_with("--") {
            opts.insert(a, it.next().ok_or(("usage", format!("{a}: a value is needed")))?);
        } else {
            words.push(a);
        }
    }
    Ok((words, opts))
}

fn new_handle() -> Result<String, Fail> {
    let mut b = [0u8; 8];
    sys::random(&mut b).map_err(fail("random"))?;
    Ok(format!("{}{:016x}", store::PREFIX, u64::from_be_bytes(b)))
}

fn create(worktree: &str, title: &str, command: &str) -> Result<Value, Fail> {
    let title: String = title.chars().filter(|c| !c.is_control()).collect();
    let cwd = std::fs::canonicalize(worktree.strip_prefix("path:").unwrap_or(worktree)).map_err(fail("no_folder"))?;
    let cwd = cwd.to_str().ok_or(("no_folder", "the path is not UTF-8".to_string()))?.to_string();
    let dir = store::enter()?;
    let handle = new_handle()?;
    let me = std::env::current_exe().map_err(fail("spawn"))?;
    let kept = std::env::vars().filter(|(k, _)| KEEP.contains(&k.as_str()) || k.starts_with("LC_"));
    let mut holder = Command::new(me)
        .args(["__hold", &handle])
        .env_clear()
        .envs(kept)
        .env("PATH", sys::PATH)
        .env("AGENT_TERM_DIR", &dir)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(fail("spawn"))?;
    let order = json!({"cwd": cwd, "title": title, "command": command});
    holder.stdin.take().map(|mut i| i.write_all(order.to_string().as_bytes()));
    let mut line = String::new();
    if let Some(out) = holder.stdout.take() {
        let _ = BufReader::new(out).read_line(&mut line);
    }
    let reply: Value = serde_json::from_str(&line).unwrap_or(json!({"error": "the holder did not start"}));
    if let Some(e) = reply["error"].as_str() {
        store::forget(&handle);
        return Err(("spawn", e.to_string()));
    }
    Ok(json!({"terminal": {"handle": handle, "paneKey": handle, "title": title, "worktreePath": cwd}}))
}

fn agents() -> Vec<Value> {
    let with_agent = store::list().into_iter().filter(|t| t["agent"].is_object());
    with_agent
        .map(|t| {
            let mut a = t["agent"].clone();
            a["kind"] = "terminal".into();
            for k in ["paneKey", "worktreeId", "title"] {
                a[k] = t[k].clone();
            }
            a
        })
        .collect()
}

/// A hook event. Always silent, never fails: a failure here must not disturb the agent.
fn hook() {
    let mut raw = Vec::new();
    let _ = std::io::stdin().read_to_end(&mut raw);
    let (Ok(handle), Ok(full)) = (std::env::var("AGENT_TERM_HANDLE"), serde_json::from_slice::<Value>(&raw)) else { return };
    let mut event = json!({});
    for k in ["hook_event_name", "agent_id", "tool_name", "last_assistant_message", "error", "reason", "session_crons"] {
        event[k] = full[k].clone();
    }
    let tasks = full["background_tasks"].as_array().into_iter().flatten();
    event["background_tasks"] = tasks.map(|t| json!({"status": t["status"], "type": t["type"], "command": t["command"].is_string()})).collect();
    if store::enter().is_ok() {
        let _ = store::ask(&handle, &json!({"op": "hook", "event": event}));
    }
}

fn hold(handle: &str) {
    let mut raw = String::new();
    let _ = std::io::stdin().read_to_string(&mut raw);
    let order = serde_json::from_str(&raw).unwrap_or_default();
    if let Err((_, why)) = store::enter().and_then(|_| hold::run(handle, &order)) {
        println!("{}", json!({"error": why}));
        std::process::exit(1);
    }
}

fn human_list() {
    let all = store::list();
    if all.is_empty() {
        println!("No terminals.");
    }
    for t in all {
        let s = |v: &Value| v.as_str().unwrap_or("").chars().filter(|c| !c.is_control()).collect::<String>();
        let state = if t["agent"].is_object() { s(&t["agent"]["state"]) } else { s(&t["verdict"]) };
        println!("{}  {:<12} {}", s(&t["handle"]), state, s(&t["title"]));
    }
}

fn act(args: &[String]) -> Result<Option<Value>, Fail> {
    let (words, opts) = parse(args)?;
    let opt = |k: &str| opts.get(k).copied();
    let need = |k: &str| opt(k).ok_or(("usage", format!("{k} is needed")));
    if words[..] == ["terminal", "create"] {
        return create(need("--worktree")?, opt("--title").unwrap_or(""), need("--command")?).map(Some);
    }
    store::enter()?;
    Ok(Some(match words[..] {
        ["terminal", "list"] => json!({"terminals": store::list()}),
        ["agent", "list"] => json!({"agents": agents()}),
        ["terminal", "send"] => {
            store::ask(need("--terminal")?, &json!({"op": "send", "text": opt("--text").unwrap_or(""), "enter": opt("--enter").is_some()}))?
        }
        ["terminal", "read"] => {
            let limit = opt("--limit").and_then(|n| n.parse::<u64>().ok()).unwrap_or(120);
            json!({"terminal": store::ask(need("--terminal")?, &json!({"op": "read", "limit": limit, "screen": opt("--screen").is_some()}))?})
        }
        ["terminal", "close"] => store::ask(need("--terminal")?, &json!({"op": "close"}))?,
        ["list"] => {
            human_list();
            return Ok(None);
        }
        ["attach", handle] => {
            attach::run(handle)?;
            return Ok(None);
        }
        _ => return Err(("usage", HELP.to_string())),
    }))
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("hook") => return hook(),
        Some("__hold") if args.len() == 2 && store::valid(&args[1]) => return hold(&args[1]),
        None | Some("--help" | "-h" | "help") => return println!("{HELP}"),
        _ => {}
    }
    match act(&args) {
        Ok(Some(result)) => println!("{}", json!({"ok": true, "result": result})),
        Ok(None) => {}
        Err((code, message)) => {
            if args.iter().any(|a| a == "--json") {
                println!("{}", json!({"ok": false, "error": {"code": code, "message": message}}));
            } else {
                eprintln!("{message}");
            }
            std::process::exit(1);
        }
    }
}
