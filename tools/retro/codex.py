"""Chats of Codex: ~/.codex/sessions/<year>/<month>/<day>/rollout-*.jsonl in the form of chats.py. Its own reviewer of permissions (guardian) is not work and is left out."""
import glob
import json
import os
import re

HOME = os.path.join(os.path.expanduser(os.environ.get("CODEX_HOME") or "~/.codex"), "sessions")
FAILED = re.compile(r'^Script failed|"exit_code":\s*[1-9]')
SHELL = re.compile(r"exec_command|^(?:exec|shell|local_shell)")


def head(path):
    """The first record: which folder the chat worked in and whose helper it is."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            first = json.loads(f.readline())
    except (OSError, ValueError):
        return None
    meta = first.get("payload") if isinstance(first, dict) and first.get("type") == "session_meta" else None
    return meta if isinstance(meta, dict) and isinstance(meta.get("cwd"), str) and meta.get("id") else None


def files(base, ours):
    """(folder's name, path) of the workshop's chats. ours(cwd) — is it the workshop's folder."""
    for path in glob.glob(os.path.join(glob.escape(base), "**", "rollout-*.jsonl"), recursive=True) if base else ():
        meta = head(path)
        if meta and not (isinstance(meta.get("source"), dict) and "other" in (meta["source"].get("subagent") or {})) and ours(meta["cwd"]):
            yield meta["cwd"], path


def key(path):
    """(key, root, is it a helper). Ids of one minute begin alike, so the end is taken."""
    meta = head(path) or {}
    own, parent = str(meta.get("id") or os.path.basename(path)[-42:-6]), meta.get("parent_thread_id")
    return (f"{parent[-8:]}/{own[-8:]}", parent, True) if parent else (own[-8:], own, False)


def words(content):
    return "\n".join(x.get("text") or "" for x in content if isinstance(x, dict)) if isinstance(content, list) else str(content or "")


def usage(o):
    """(id of the answer, tokens) or None. Its input includes what was read again."""
    p = o.get("payload")
    if o.get("type") != "token_usage_record" or not isinstance(p, dict) or not isinstance(p.get("usage"), dict):
        return None
    u = p["usage"]
    again = u.get("cached_input_tokens") or 0
    return p.get("response_id") or "", {"new": max(0, (u.get("input_tokens") or 0) - again), "reread": again, "out": u.get("output_tokens") or 0}


def record(o):
    """[(kind, text, name, id, is it an error)]; kind "person" — a message typed into the chat."""
    p = o.get("payload")
    if not isinstance(p, dict):
        return []
    kind, typ = o.get("type"), p.get("type")
    if kind == "event_msg":
        item = p.get("item") if typ == "item_completed" and isinstance(p.get("item"), dict) else {}
        if item.get("type") == "UserMessage":
            return [("person", words(item.get("content")), "", "", False)]
        return [("interrupt", "[Request interrupted]", "", "", False)] if typ == "turn_aborted" else []
    if kind != "response_item":
        return []
    if typ in ("custom_tool_call", "function_call"):
        name, text = p.get("name") or "", str(p.get("input") if typ == "custom_tool_call" else p.get("arguments") or "")
        return [("call", text, "Bash" if SHELL.search(name) else name, p.get("call_id") or "", False)]
    if typ in ("custom_tool_call_output", "function_call_output"):
        text = words(p.get("output"))
        return [("result", text, "", p.get("call_id") or "", bool(FAILED.search(text)))]
    if typ == "message" and p.get("role") == "assistant" and words(p.get("content")).strip():
        return [("say", words(p["content"]), "", "", False)]
    return []
