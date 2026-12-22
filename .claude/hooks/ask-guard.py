#!/usr/bin/env python3
"""PreToolUse hook (AskUserQuestion) — neither a launched agent nor the dispatcher asks in a window.

Why: an agent in a terminal nobody looks at that calls
AskUserQuestion stops and waits; nobody can answer it from the command line, only by closing
the tab. Agents launched by the dispatcher carry ``UML_ROLE`` (tools/dispatch/CONTRACT.md):
for them the call is denied and the reason tells where the question goes instead — one line
``needs_owner`` in the status file, everything else decided and reported as an assumption.
The dispatcher chat (``dispatcher.json``) is denied too: an open window keeps its turn unfinished, the watcher
does not run, and leads wait. Ordinary chats ask as usual. Bad input never blocks.

Registered in .claude/settings.json (dispatcher) and tools/dispatch/agent-settings.json (with ``permissions.deny: AskUserQuestion``
as the first line of defence). Test it without a session::

    printf '{"tool_name":"AskUserQuestion"}' | UML_ROLE=worker .claude/hooks/ask-guard.py
"""
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402

REASON = ("Questions go only through the status: write needs_owner as one line in {status} "
          "and go on; decide the rest yourself and name it in the report as an assumption.")
DISPATCHER_REASON = ("A question window stops the dispatcher: while it is open, the watcher does not run. Ask as text in the answer, "
                     "one line \"decide · <what> · recommendation\", and end the turn; go on with the rest by the recommendation.")


def decide(data: dict, env) -> dict | None:
    if data.get("tool_name") != "AskUserQuestion":
        return None
    if env.get("UML_ROLE"):
        reason = REASON.format(status=env.get("UML_STATUS") or "$UML_STATUS (the status file named in the brief)")
    elif hooklib.role(data, env) == "dispatcher":
        reason = DISPATCHER_REASON
    else:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    out = decide(data if isinstance(data, dict) else {}, os.environ)
    if out:
        print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
