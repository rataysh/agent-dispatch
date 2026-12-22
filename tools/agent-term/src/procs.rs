//! The process tree of a terminal: stopping without orphans. A process is known by its number and start time — the number may have gone to another one.

use std::collections::HashSet;
use std::process::Command;
use std::time::{Duration, Instant};

pub type Proc = (i32, String); // number, start time

fn table() -> Vec<(i32, i32, String)> {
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

pub fn started(pid: i32) -> String {
    table().into_iter().find(|p| p.0 == pid).map(|p| p.2).unwrap_or_default()
}

/// Those of `known` that are alive, and all their descendants.
fn alive(known: &HashSet<Proc>) -> HashSet<Proc> {
    let all = table();
    let mut out: HashSet<Proc> = HashSet::new();
    for (pid, _, start) in &all {
        if known.contains(&(*pid, start.clone())) {
            out.insert((*pid, start.clone()));
        }
    }
    loop {
        let ids: HashSet<i32> = out.iter().map(|p| p.0).collect();
        let more: Vec<Proc> = all.iter().filter(|p| ids.contains(&p.1) && !ids.contains(&p.0)).map(|p| (p.0, p.2.clone())).collect();
        if more.is_empty() {
            return out;
        }
        out.extend(more);
    }
}

fn signal(procs: &HashSet<Proc>, sig: i32) {
    for (pid, _) in procs.iter().filter(|p| p.0 > 1) {
        // SAFETY: plain kill(2); the number was just checked against the start time.
        unsafe { libc::kill(*pid, sig) };
    }
}

/// Politely first, by force after `grace`. true — nobody is left.
pub fn stop_tree(root: Proc, grace: Duration) -> bool {
    let mut known = alive(&HashSet::from([root]));
    signal(&known, libc::SIGHUP);
    signal(&known, libc::SIGTERM);
    let end = Instant::now() + grace;
    while !known.is_empty() && Instant::now() < end {
        std::thread::sleep(Duration::from_millis(100));
        known = alive(&known);
    }
    for _ in 0..20 {
        if known.is_empty() {
            return true;
        }
        signal(&known, libc::SIGKILL);
        std::thread::sleep(Duration::from_millis(50));
        known = alive(&known);
    }
    false
}
