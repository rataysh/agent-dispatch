//! The process tree of a terminal: stopping without orphans. A process is known by its number and start time — the number may have gone to another one.

use crate::sys;
use std::collections::HashSet;
use std::time::{Duration, Instant};

pub type Proc = (i32, String); // number, start time

pub fn started(pid: i32) -> String {
    sys::processes().into_iter().find(|p| p.0 == pid).map(|p| p.2).unwrap_or_default()
}

/// Those of `known` that are alive, and all their descendants.
fn alive(known: &HashSet<Proc>) -> HashSet<Proc> {
    let all = sys::processes();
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

/// Politely first, by force after `grace`. true — nobody is left.
pub fn stop_tree(root: Proc, grace: Duration) -> bool {
    let mut known = alive(&HashSet::from([root]));
    known.iter().for_each(|p| sys::ask_to_stop(p.0));
    let end = Instant::now() + grace;
    while !known.is_empty() && Instant::now() < end {
        std::thread::sleep(Duration::from_millis(100));
        known = alive(&known);
    }
    for _ in 0..20 {
        if known.is_empty() {
            return true;
        }
        known.iter().for_each(|p| sys::kill(p.0));
        std::thread::sleep(Duration::from_millis(50));
        known = alive(&known);
    }
    false
}
