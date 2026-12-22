//! OSC 7501: the program itself tells the terminal what it is doing (superlogical.com/rex/docs/build/program-status, revision 0.4).
//! Codex and Antigravity do this. Foreign input: a message that is not understood is dropped whole, as the description says.

use std::collections::BTreeMap;

/// The answer to "do you understand?": without it Antigravity stays silent.
pub const REPLY: &[u8] = b"\x1b]7501;?:states=idle,working,done,blocked,error:kinds=permission,question,auth\x1b\\";
const MAX_RECORDS: usize = 64;

pub struct Record {
    pub state: String,
    pub app: String,
    pub msg: String,
}

/// Records by id; "" is the program itself, the others are its parts.
#[derive(Default)]
pub struct Board(BTreeMap<String, Record>);

fn base64(text: &str, max: usize) -> Option<String> {
    let (mut out, mut acc, mut bits) = (vec![], 0u32, 0);
    for c in text.trim_end_matches('=').bytes() {
        let six = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/".iter().position(|x| *x == c)?;
        acc = (acc << 6 | six as u32) & 0xffff;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push((acc >> bits) as u8);
        }
    }
    let text = String::from_utf8(out).ok()?;
    (text.len() <= max && !text.chars().any(char::is_control)).then_some(text)
}

fn name(s: &str) -> bool {
    (1..=32).contains(&s.len()) && s.bytes().all(|b| b.is_ascii_alphanumeric() || b"_.+-".contains(&b))
}

impl Board {
    /// true — the message is accepted.
    pub fn apply(&mut self, body: &str) -> bool {
        let pairs: BTreeMap<&str, &str> = body.split(':').filter_map(|p| p.split_once('=')).map(|(k, v)| (k.trim(), v.trim())).collect();
        let get = |k: &str| pairs.get(k).copied().unwrap_or("");
        let id = get("id");
        if body.len() > 4096 || id.len() > 128 || (pairs.contains_key("id") && !id.split('/').all(name)) {
            return false;
        }
        let (Some(msg), Some(_)) = (base64(get("msg"), 2048), base64(get("title"), 192)) else { return false };
        match get("state") {
            "clear" => self.0.retain(|k, _| !id.is_empty() && k != id && !k.starts_with(&format!("{id}/"))),
            state @ ("idle" | "working" | "done" | "blocked" | "error") if self.0.contains_key(id) || self.0.len() < MAX_RECORDS => {
                let app = if name(get("app")) { get("app") } else { "" };
                self.0.insert(id.into(), Record { state: state.into(), app: app.into(), msg });
            }
            _ => return false,
        }
        true
    }

    /// What to show for the whole terminal: a question anywhere comes first, otherwise the program itself.
    pub fn main(&self) -> Option<&Record> {
        self.0.values().find(|r| r.state == "blocked").or_else(|| self.0.get(""))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn board(all: &[&str]) -> Board {
        let mut b = Board::default();
        all.iter().for_each(|s| {
            b.apply(s);
        });
        b
    }

    fn state(all: &[&str]) -> Option<String> {
        board(all).main().map(|r| r.state.clone())
    }

    #[test]
    fn question_of_a_part_wins_until_it_is_cleared() {
        let asked = ["state=working:app=codex", "state=blocked:id=startup/trust"];
        assert_eq!(state(&asked).as_deref(), Some("blocked"));
        assert_eq!(state(&[asked[0], asked[1], "state=clear:id=startup"]).as_deref(), Some("working"));
        assert_eq!(state(&[asked[0], asked[1], "state=clear"]), None);
    }

    #[test]
    fn message_is_decoded() {
        let b = board(&["state=done:app=antigravity:msg=Z3LDtsOfZQ=="]);
        assert_eq!(b.main().map(|r| (r.app.as_str(), r.msg.as_str())), Some(("antigravity", "größe")));
    }

    #[test]
    fn broken_report_changes_nothing() {
        for bad in ["state=naïf", "app=codex", "state=done:id=a//b", "state=done:msg=@@", "state=done:msg=Cg=="] {
            assert_eq!(state(&["state=working", bad]).as_deref(), Some("working"), "{bad}");
        }
        assert_eq!(state(&["state=working:größe=1:rubbish"]).as_deref(), Some("working"));
    }
}
