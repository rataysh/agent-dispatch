#!/usr/bin/env python3
"""UserPromptSubmit hook — the owner's words name this chat the hub dispatcher.

Why: the dispatcher's Stop watcher (tools/agent-hooks/wake.sh → `dispatch watch`) used to belong to
whichever chat's watcher started first. Now the owner names it: a prompt that starts with (or is), or has a sentence starting with,
"/dispatch", "you are the dispatcher", "be the dispatcher" or "take the dispatcher role" (any case; other languages — `claim` in the words files) writes this
session's id to ``$UML_STATE/dispatcher.json`` {session_id, cwd, since} atomically. The old
dispatcher's watcher sees the change within a second and exits 0 quietly; the new chat's watcher
takes the lock after its next turn.

Only when ``UML_ROLE`` is unset (launched agents are never the dispatcher). Never blocks the prompt
(so the /dispatch skill still starts); bad input or any error → exit 0 silently. Test it::

    printf '{"session_id":"s1","prompt":"you are the dispatcher","cwd":"/tmp"}' | UML_STATE=/tmp/st \\
        .claude/hooks/dispatcher-claim.py
"""
import json
import os
from pathlib import Path
import sys


def main() -> int:
    if os.environ.get("UML_ROLE"):
        return 0
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(data, dict) or not data.get("session_id"):
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "dispatch"))
    import dispatch_core as core

    if not core.is_claim(data.get("prompt")):
        return 0
    paths = core.Paths()
    import machines
    if why := machines.why_no_dispatcher(paths.state):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": why}}, ensure_ascii=False))
        return 0
    core.write_dispatcher(paths, str(data["session_id"]), data.get("cwd"))
    print(json.dumps({"systemMessage": core.CLAIM_NOTE,
                      "hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                             "additionalContext": core.CLAIM_NOTE}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # the hook never gets in the way of the owner's prompt
        sys.exit(0)
