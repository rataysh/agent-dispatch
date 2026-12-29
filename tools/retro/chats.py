"""Reads the workshop's chats from ~/.claude/projects and those of Codex (codex.py): only its own folders, only reading."""
import glob
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dispatch"))
import codex  # noqa: E402
import repos  # noqa: E402  projects from other repositories
import speech  # noqa: E402  how a lead's chat begins, in the languages of this workshop
import workshop  # noqa: E402  the name of the workshop and the folder of copies

TOKENS = {"input_tokens": "new", "cache_creation_input_tokens": "new",
          "cache_read_input_tokens": "reread", "output_tokens": "out"}
LEAD = speech.local().lead_start
BRIEF = re.compile(r"[^/~]{1,80}[/~][^\n?]*/briefs/[\w.-]+-\d{4}-\d{6}[\w-]*\.md(?![A-Za-z0-9_-])[^?]{0,400}\Z")  # the same in any language, also of an earlier workshop
SERVICE = re.compile(
    r"^(?:<(?:command-|local-command|task-notification|agent-message|bash-|artifact-content)|"
    r"This session is being continued|\[Request interrupted|──── From:|\[SYSTEM NOTIFICATION|Caveat:)")
STRIP = re.compile(r"<system-reminder>.*?(?:</system-reminder>|\Z)", re.S)
PASTE = re.compile(r"<pasted_content[^>]*>.*?(?:</pasted_content[^>]*>|\Z)", re.S)


@dataclass
class Event:
    line: int
    ts: float
    kind: str           # call | result | say | owner | dispatcher | interrupt | stop
    text: str = ""
    name: str = ""      # the tool or the hook
    id: str = ""
    error: bool = False
    timeout: bool = False


@dataclass
class Chat:
    key: str            # 1a2b3c4d, or 1a2b3c4d/a14b8033 for a subagent
    root: str
    file: str
    folder: str
    sub: bool = False
    lead: bool = False
    copy: bool = False  # it stands in a folder where agents work
    begun: bool = False
    events: list = field(default_factory=list)
    usage: dict = field(default_factory=dict)   # response id → {new, reread, out}

    def tokens(self):
        total = {"new": 0, "reread": 0, "out": 0}
        for u in self.usage.values():
            for k in total:
                total[k] += u[k]
        return total


def stamp(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError, TypeError):
        return None


def folder_name(path):
    return re.sub(r"[^A-Za-z0-9]", "-", str(path).rstrip("/"))


def copies_names():
    """Names of the folders where runs' copies are or were."""
    return [folder_name(d) for d in workshop.copies_dirs()]


def neighbours(folder):
    """Paths of folders next to this one whose name only begins with its name: my-hub-tools is another project, not my-hub/tools."""
    folder = str(folder).rstrip("/")
    return [p for p in glob.glob(glob.escape(folder) + "[!A-Za-z0-9]*") if os.path.isdir(p)]


def workshop_dirs(base):
    """Folders of the workshop's chats. The name is the path where every character except letters and digits became "-".

    Other folders are not opened at all; probes of the dispatcher (…-probe…) are not work and are left out too.
    """
    ours = ours_by_name()
    return [os.path.join(base, name) for name in (sorted(os.listdir(base)) if os.path.isdir(base) else []) if ours(name)]


def ours_by_name():
    """The question "is a folder with this name the workshop's", answered for many folders."""
    main, copies = folder_name(workshop.main_copy()), copies_names()
    try:
        clones = sorted({folder_name(home.clone) for home in repos.table().values()})
    except repos.Broken:
        clones = []
    ours = (workshop.main_copy(), *workshop.copies_dirs())
    others = [n for d in ours for p in neighbours(d) if not any(str(o).startswith(p + "/") for o in ours) and (n := folder_name(p)) not in (main, *copies, *clones)]

    def mine_is(name):
        mine = (name in (main, *copies) or name.startswith((main + "--claude-worktrees-", main + "-projects-",
                                                         main + "-tools", *(c + "-" for c in copies)))
                or name in clones or name.startswith(tuple(c + "--claude-worktrees-" for c in clones)))
        if any(name == o or name.startswith(o + "-") for o in others) and name not in clones:
            return False
        return mine and not name.startswith(tuple(c + "-probe" for c in copies))
    return mine_is


def chat_files(base, of_codex=None):
    if of_codex:
        ours = ours_by_name()
        yield from ((folder_name(cwd), path) for cwd, path in codex.files(of_codex, lambda cwd: ours(folder_name(cwd))))
    for folder in workshop_dirs(base):
        for path in glob.glob(os.path.join(glob.escape(folder), "**", "*.jsonl"), recursive=True):
            rel = os.path.relpath(path, folder).split(os.sep)
            if len(rel) == 1 or "subagents" in rel:
                yield folder, path


def chat_key(path, folder):
    if os.path.basename(path).startswith("rollout-"):
        return codex.key(path)
    rel = os.path.relpath(path, folder).split(os.sep)
    name = os.path.splitext(rel[-1])[0]
    if len(rel) == 1:
        return name[:8], name, False
    return rel[0][:8] + "/" + re.sub(r"^agent-", "", name)[:8], rel[0], True


def plain(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(x.get("text") or "" for x in content if isinstance(x, dict) and x.get("type") == "text")
    return ""


def result_text(content):
    return content if isinstance(content, str) else plain(content)


def owner_words(text):
    """The person's words without service inserts; empty — the person wrote nothing here."""
    text = STRIP.sub("", text or "").strip()
    if SERVICE.match(text):
        return ""
    return PASTE.sub("[paste]", text).strip()


def answers(result):
    """Free answers of the owner to an agent's questions; picking a ready option is not words."""
    if not isinstance(result, dict) or not isinstance(result.get("answers"), dict):
        return []
    labels = {o.get("label") for q in result.get("questions") or [] if isinstance(q, dict)
              for o in q.get("options") or [] if isinstance(o, dict)}
    flat = [x for a in result["answers"].values() for x in (a if isinstance(a, list) else [a])]
    out = []
    for text in flat:
        rest = str(text)
        for label in sorted((x for x in labels if x), key=len, reverse=True):
            rest = rest.replace(label, "")
        if len(rest.strip(" ,;")) > 3 and not rest.startswith("The user did not answer"):
            out.append(rest.strip(" ,;"))
    return out


def kind_of(origin):
    return origin.get("kind") if isinstance(origin, dict) else None


def typed(chat, no, ts, text):
    """A message typed into a chat: from the owner, or from the dispatcher once the chat has turned out to be a lead's."""
    first, chat.begun = not chat.begun, chat.begun or bool(text)
    if first and (LEAD.match(text) or chat.copy and BRIEF.match(text)):  # later the same words are somebody talking about a brief
        chat.lead = True            # from here the dispatcher writes to this chat, not the owner
    elif text:
        yield Event(no, ts, "dispatcher" if chat.lead else "owner", text)


def parse_record(chat, no, o, ts):
    """One line of a chat → events. Tokens are summed separately, by response id."""
    if isinstance(o.get("payload"), dict):  # Codex
        for kind, text, name, id_, error in codex.record(o):
            if kind != "person":
                yield Event(no, ts, kind, text, name, id_, error)
            elif not chat.sub:
                yield from typed(chat, no, ts, owner_words(text))
        return
    msg = o.get("message") if isinstance(o.get("message"), dict) else {}
    content = msg.get("content")
    typ = o.get("type")
    if typ == "assistant":
        for c in content if isinstance(content, list) else []:
            if c.get("type") == "tool_use":
                inp = c.get("input") or {}
                text = inp.get("command") if isinstance(inp, dict) and isinstance(inp.get("command"), str) \
                    else json.dumps(inp, ensure_ascii=False)
                yield Event(no, ts, "call", text, c.get("name") or "", c.get("id") or "")
            elif c.get("type") == "text" and (c.get("text") or "").strip():
                yield Event(no, ts, "say", c["text"])
        return
    if typ == "attachment":
        a = o.get("attachment") or {}
        if a.get("type") == "hook_blocking_error":
            err = a.get("blockingError") or {}
            yield Event(no, ts, "stop", str(err.get("blockingError") or ""), str(err.get("command") or ""))
        elif a.get("type") == "queued_command" and kind_of(a.get("origin")) == "human" and not a.get("isMeta"):
            text = owner_words(plain(a.get("prompt")))
            if text and not chat.sub:
                yield Event(no, ts, "dispatcher" if chat.lead else "owner", text)
        return
    if typ != "user":
        return
    res = o.get("toolUseResult")
    for c in content if isinstance(content, list) else []:
        if isinstance(c, dict) and c.get("type") == "tool_result":
            yield Event(no, ts, "result", result_text(c.get("content")), "", c.get("tool_use_id") or "",
                        bool(c.get("is_error")), bool(isinstance(res, dict) and res.get("timedOutAfterMs")))
    if chat.sub:
        return
    for text in answers(res):
        yield Event(no, ts, "owner", text)
    raw = plain(content)
    if raw.startswith("[Request interrupted"):
        yield Event(no, ts, "interrupt", raw)
    elif kind_of(o.get("origin")) == "human" and not o.get("isMeta") and not o.get("isCompactSummary"):
        yield from typed(chat, no, ts, owner_words(raw))


def load_chat(folder, path, since, until, seen, billed, copies=()):
    key, root, sub = chat_key(path, folder)
    name = os.path.basename(folder)
    chat = Chat(key, root, path, name, sub, copy=any(name == c or name.startswith(c + "-") for c in copies))
    with open(path, encoding="utf-8", errors="replace") as fh:
        for no, line in enumerate(fh, 1):
            if '"timestamp"' not in line:
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue                # the record broke off half-way
            if not isinstance(o, dict):
                continue
            ts = stamp(o.get("timestamp"))
            if ts is None:
                continue
            events = list(parse_record(chat, no, o, ts))    # before filtering: a lead's chat is known by its first line
            if ts < since or ts >= until or o.get("uuid") in seen:
                continue
            if o.get("uuid"):
                seen.add(o["uuid"])     # a chat continued in a new file copies the old records
            msg = o.get("message")
            if o.get("type") == "assistant" and isinstance(msg, dict) and isinstance(msg.get("usage"), dict):
                bill(chat, billed, msg)
            if got := codex.usage(o):
                keep_most(chat, billed, *got)
            for e in events:
                last = next((x for x in reversed(chat.events[-12:]) if x.kind == e.kind), None)
                if e.kind in ("owner", "dispatcher") and last and last.text == e.text:
                    continue            # a queued message comes once more as an ordinary line
                chat.events.append(e)
    return chat


def bill(chat, billed, msg):
    """One model response takes several lines with the same id: the largest is taken, not the sum."""
    sums = {"new": 0, "reread": 0, "out": 0}
    for k, to in TOKENS.items():
        sums[to] += msg["usage"].get(k) or 0
    keep_most(chat, billed, msg.get("id") or "", sums)


def keep_most(chat, billed, mid, sums):
    owner = billed.setdefault(mid, chat)
    old = owner.usage.get(mid, {"new": 0, "reread": 0, "out": 0})
    owner.usage[mid] = {k: max(old[k], sums[k]) for k in sums}


def load(base, since, until, skip=(), of_codex=None):
    files = []
    for folder, path in chat_files(base, of_codex):
        mtime = os.path.getmtime(path)
        if mtime >= since and chat_key(path, folder)[1] not in skip:
            files.append((mtime, folder, path))    # untouched since the start of the period: no records of it inside
    seen, billed, out, copies = set(), {}, [], copies_names()
    for _, folder, path in sorted(files):
        chat = load_chat(folder, path, since, until, seen, billed, copies)
        if chat.events or chat.usage:
            out.append(chat)
    return out
