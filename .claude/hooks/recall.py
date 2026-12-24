#!/usr/bin/env python3
"""SessionStart hook (startup|compact|resume) — an agent or the dispatcher picks up where it stopped.

Why: after auto-compaction an agent keeps a summary, not the task; it drifts or stops. If
``UML_BRIEF`` is set (tools/dispatch/CONTRACT.md), print ≤ 1 KB of context: the brief path,
the status path, its ``next:`` line and "re-read the brief and continue the top open line".
On ``startup`` it speaks only if the status already has ``next`` (the run was restarted); a first start
has its brief in the prompt. The dispatcher chat ($UML_STATE/dispatcher.json) gets: take the state
from ``dispatch recover/status/inbox``, not from memory. A normal chat — silent. Bad input never blocks.
"""
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402

LIMIT = 1024
DISPATCHER = ("This chat is the hub dispatcher (skill dispatch). The context was compacted or the session resumed: take the state "
              "from `tools/dispatch/dispatch recover`, then `status` and `inbox`, not from memory. You hand tasks over at once and do not study or edit projects, "
              "checked work is merged without asking, publishing needs the card PROJECT.md or the owner's \"go\".")
NEXT = "next from the status"


def is_dispatcher(data: dict, env) -> bool:
    if env.get("UML_ROLE") or not data.get("session_id"):
        return False
    try:
        named = json.loads((hooklib.state_dir(env) / "dispatcher.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(named, dict) and named.get("session_id") == data["session_id"]


def text_for(env) -> str:
    brief = env.get("UML_BRIEF")
    if not brief:
        return ""
    status = env.get("UML_STATUS", "")
    lines = [f"Brief: {brief}"]
    if status:
        lines.append(f"Status: {status}")
        try:
            m = re.search(r"^\s*next\s*:\s*(.+)$", Path(status).read_text(encoding="utf-8"), re.M)
        except OSError:
            m = None
        if m:
            lines.append(f"{NEXT}: {m.group(1).strip()[:300]}")
    lines.append("The context was compacted or the session resumed: re-read the brief and continue "
                 "the top open line.")
    out = "\n".join(lines)
    return out.encode("utf-8")[:LIMIT].decode("utf-8", "ignore")


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        data = {}
    data = data if isinstance(data, dict) else {}
    source = data.get("source")
    if source not in (None, "startup", "compact", "resume"):
        return 0
    out = text_for(os.environ)
    if source == "startup" and NEXT not in out:
        out = ""
    if not out and source != "startup" and is_dispatcher(data, os.environ):
        out = DISPATCHER
    if out:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
