#!/usr/bin/env python3
"""SessionStart and SubagentStart hook: puts stacks/<stack>/CLAUDE.md into the context of a project's session.

Why a hook and not `@../../stacks/<stack>/CLAUDE.md`: an import from outside the project folder (and a symlink in
.claude/rules/) opens "Allow external CLAUDE.md file imports?", and an agent in Orca hangs on it.
Usage: rules.py <stack>. Any error: nothing is printed, exit 0.
"""
import json
from pathlib import Path
import sys

STACKS = Path(__file__).resolve().parent


def main() -> int:
    try:
        event = json.load(sys.stdin)["hook_event_name"]
        text = (STACKS / sys.argv[1] / "CLAUDE.md").read_text(encoding="utf-8")
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return 0
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext":
                      f"Rules of this project's stack (file stacks/{sys.argv[1]}/CLAUDE.md, links start from its folder):\n\n{text}"}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
