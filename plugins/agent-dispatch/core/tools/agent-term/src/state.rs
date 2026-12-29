//! The agent's state: for Claude — from hook events, for Codex and Antigravity — from their messages to the terminal (status.rs).
//! The screen is not parsed: no events — None ("unknown").

use crate::status::Board;
use serde_json::Value;

/// Parallel tool calls start together with a question; a later start means the question was answered.
const SIBLING_MS: u64 = 2_000;

#[derive(Default)]
pub struct Agent {
    pub state: Option<&'static str>,
    pub message: String,
    pub updated: u64,
    pub name: String,
    /// The turn is over; background work or a timer will wake the agent up.
    pub parked: bool,
    hooked: bool,
    worked: bool,
    board: Board,
    wait: Option<Wait>,
}

struct Wait {
    agent: String,
    tool: String,
    since: u64,
    before: &'static str,
}

fn text<'a>(event: &'a Value, key: &str) -> &'a str {
    event[key].as_str().unwrap_or("")
}

/// The turn ended, but a background task or a timer will wake the agent up. A watch without a command of its own is not work: a published
/// page leaves one behind for as long as the chat is open.
fn will_wake(event: &Value) -> bool {
    let over = ["completed", "failed", "killed", "stopped", "cancelled"];
    let watch = |t: &Value| text(t, "type") == "monitor" && t["command"] == false;
    let live = |t: &Value| !over.contains(&text(t, "status")) && !watch(t);
    event["background_tasks"].as_array().is_some_and(|l| l.iter().any(live))
        || event["session_crons"].as_array().is_some_and(|l| !l.is_empty())
}

impl Agent {
    pub fn apply(&mut self, event: &Value, now: u64) {
        let (name, agent, tool) = (text(event, "hook_event_name"), text(event, "agent_id"), text(event, "tool_name"));
        let lead = agent.is_empty();
        match name {
            "PermissionRequest" | "Elicitation" => self.ask(agent, tool, now),
            "PreToolUse" if tool == "AskUserQuestion" => self.ask(agent, tool, now),
            "PreToolUse" | "PostToolUse" | "PostToolUseFailure" | "ElicitationResult" => {
                if let Some(w) = &self.wait {
                    let answered = match name {
                        "PreToolUse" => now.saturating_sub(w.since) > SIBLING_MS,
                        "ElicitationResult" => true,
                        _ => w.tool == tool,
                    };
                    if w.agent == agent && answered {
                        self.state = Some(w.before);
                        self.wait = None;
                    }
                } else if lead || self.state.is_none() {
                    self.state = Some("working");
                }
            }
            "UserPromptSubmit" if lead => self.turn("working"),
            "Stop" | "StopFailure" if lead => {
                self.message = text(event, "last_assistant_message").to_string();
                if self.message.is_empty() {
                    self.message = text(event, "error").to_string();
                }
                self.turn(if name == "Stop" && will_wake(event) { "working" } else { "done" });
            }
            "Interrupt" if lead => {
                self.message = "the turn was interrupted".into();
                self.turn("done");
            }
            "SessionEnd" if !matches!(text(event, "reason"), "clear" | "resume") => {
                self.state = None;
                self.wait = None;
            }
            _ => return,
        }
        if lead {
            self.parked = name == "Stop" && will_wake(event);
        }
        (self.name, self.hooked) = ("claude".into(), true);
        self.updated = now;
    }

    /// What the program says about itself. Hooks know more: where they exist, this is not needed.
    pub fn report(&mut self, body: &str, now: u64) {
        if self.hooked || !self.board.apply(body) {
            return;
        }
        self.updated = now;
        let Some(r) = self.board.main() else {
            self.state = None;
            return;
        };
        if !r.app.is_empty() {
            self.name = r.app.clone();
        }
        let was = self.state;
        self.state = match r.state.as_str() {
            "working" => Some("working"),
            "blocked" => Some("waiting"),
            // before the first turn the program has only opened; a question at the start (login, trust) was not a turn
            "idle" if !self.worked => None,
            _ => Some("done"),
        };
        self.worked |= self.state == Some("working");
        match r.state.as_str() {
            "done" | "error" | "blocked" => self.message = r.msg.clone(),
            "idle" if self.worked && was != Some("done") => self.message = "the turn was interrupted".into(),
            _ => {}
        }
        if r.state == "error" && self.message.is_empty() {
            self.message = "the turn ended with an error".into();
        }
    }

    fn turn(&mut self, state: &'static str) {
        self.state = Some(state);
        self.wait = None;
    }

    fn ask(&mut self, agent: &str, tool: &str, now: u64) {
        let before = self.wait.as_ref().map_or(self.state.unwrap_or("working"), |w| w.before);
        self.wait = Some(Wait { agent: agent.into(), tool: tool.into(), since: now, before });
        self.state = Some("waiting");
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn run(events: &[(u64, Value)]) -> Agent {
        let mut a = Agent::default();
        events.iter().for_each(|(t, e)| a.apply(e, *t));
        a
    }

    fn ev(name: &str, tool: &str) -> Value {
        json!({"hook_event_name": name, "tool_name": tool})
    }

    #[test]
    fn unknown_until_first_event_and_after_exit() {
        assert_eq!(run(&[(1, ev("SessionStart", ""))]).state, None);
        assert_eq!(run(&[(1, ev("UserPromptSubmit", "")), (2, ev("SessionEnd", ""))]).state, None);
    }

    #[test]
    fn a_watch_of_a_published_page_is_not_work() {
        let stop = |tasks: Value| run(&[(1, ev("UserPromptSubmit", "")), (2, json!({"hook_event_name": "Stop", "background_tasks": tasks}))]).state;
        assert_eq!(stop(json!([{"status": "running", "type": "monitor", "command": false}])), Some("done"));
        assert_eq!(stop(json!([{"status": "running", "type": "monitor", "command": true}])), Some("working"));
        assert_eq!(stop(json!([{"status": "running", "type": "shell", "command": true}])), Some("working"));
        assert_eq!(stop(json!([{"status": "running"}])), Some("working"));
    }

    #[test]
    fn a_turn_over_with_background_work_is_told_from_work() {
        let stop = json!({"hook_event_name": "Stop", "background_tasks": [{"status": "running", "type": "shell"}]});
        let mut a = run(&[(1, ev("UserPromptSubmit", "")), (2, stop)]);
        assert_eq!((a.state, a.parked), (Some("working"), true));
        a.apply(&json!({"hook_event_name": "PostToolUse", "tool_name": "Bash", "agent_id": "helper"}), 3);
        assert!(a.parked); // a helper works, the lead still waits
        a.apply(&ev("UserPromptSubmit", ""), 4);
        assert_eq!((a.state, a.parked), (Some("working"), false));
    }

    fn told(all: &[&str]) -> (Option<&'static str>, String) {
        let mut a = Agent::default();
        all.iter().for_each(|s| a.report(s, 1));
        (a.state, a.message)
    }

    #[test]
    fn codex_and_antigravity_tell_it_themselves() {
        // recorded with Codex 0.178 and Antigravity 1.6.1
        let start = ["state=blocked:kind=auth:app=antigravity:msg=U2lnbiBpbiByZXF1aXJlZA==", "state=idle:app=antigravity"];
        assert_eq!(told(&start[..1]), (Some("waiting"), "Sign in required".into()));
        assert_eq!(told(&start).0, None);
        let (idle, work, ask) = ("state=idle:app=codex", "state=working:app=codex", "state=blocked:app=codex:kind=permission");
        assert_eq!(told(&[idle, work, ask]).0, Some("waiting"));
        assert_eq!(told(&[idle, work, ask, work]).0, Some("working"));
        let done = "state=done:app=antigravity:msg=Z3LDtsOfZQ==";
        assert_eq!(told(&[work, done, idle]), (Some("done"), "größe".into()));
        assert_eq!(told(&[work, idle]), (Some("done"), "the turn was interrupted".into()));
        assert_eq!(told(&[work, "state=error:app=codex"]), (Some("done"), "the turn ended with an error".into()));
        assert_eq!(told(&[work, "state=clear"]).0, None);
    }

    #[test]
    fn hooks_are_stronger_than_reports() {
        let mut a = run(&[(1, ev("PermissionRequest", "Bash"))]);
        a.report("state=done:app=x", 2);
        assert_eq!((a.state, a.name.as_str()), (Some("waiting"), "claude"));
    }

    #[test]
    fn turn_question_answer_done() {
        let mut a = run(&[(1, ev("UserPromptSubmit", "")), (2, ev("PreToolUse", "Bash")), (3, ev("PermissionRequest", "Bash"))]);
        assert_eq!(a.state, Some("waiting"));
        a.apply(&ev("PostToolUse", "Read"), 4); // the parallel call ended, the question is still on the screen
        a.apply(&ev("PreToolUse", "Grep"), 5);
        assert_eq!(a.state, Some("waiting"));
        a.apply(&ev("PostToolUse", "Bash"), 6);
        assert_eq!(a.state, Some("working"));
        a.apply(&json!({"hook_event_name": "Stop", "last_assistant_message": "größe"}), 7);
        assert_eq!((a.state, a.message.as_str(), a.updated), (Some("done"), "größe", 7));
    }

    #[test]
    fn later_tool_means_the_question_was_answered() {
        assert_eq!(run(&[(1, ev("PermissionRequest", "Bash")), (9_000, ev("PreToolUse", "Read"))]).state, Some("working"));
    }

    #[test]
    fn interrupt_ends_the_turn() {
        assert_eq!(run(&[(1, ev("PermissionRequest", "Bash")), (2, ev("Interrupt", ""))]).state, Some("done"));
    }

    #[test]
    fn background_work_keeps_the_turn_open() {
        let stop = |status: &str| json!({"hook_event_name": "Stop", "background_tasks": [{"id": "1", "status": status}]});
        assert_eq!(run(&[(1, stop("running"))]).state, Some("working"));
        assert_eq!(run(&[(1, stop("completed"))]).state, Some("done"));
    }

    #[test]
    fn subagent_does_not_reopen_or_end_the_turn() {
        let sub = |name: &str| json!({"hook_event_name": name, "tool_name": "Bash", "agent_id": "a1"});
        assert_eq!(run(&[(1, ev("Stop", "")), (2, sub("PostToolUse"))]).state, Some("done"));
        assert_eq!(run(&[(1, ev("UserPromptSubmit", "")), (2, sub("Stop"))]).state, Some("working"));
        assert_eq!(run(&[(1, ev("Stop", "")), (2, sub("PermissionRequest")), (3, sub("PostToolUse"))]).state, Some("done"));
    }
}
