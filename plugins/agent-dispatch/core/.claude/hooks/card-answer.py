#!/usr/bin/env python3
"""UserPromptSubmit hook of the dispatcher's chat — an answer copied from the live page takes its card off "Waiting for you".

Why: a card without a number left the page only when the dispatcher remembered to drop it, and the owner saw what they had already answered (25.12.2026).
What counts as an answer and how it is kept until it has an outcome — tools/dispatch/replies.py. Never blocks the prompt. Test it::

    printf '{"session_id":"s1","prompt":"«Paint for the door»: blue"}' | UML_STATE=/tmp/st .claude/hooks/card-answer.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402


def main() -> str:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return ""
    if not isinstance(data, dict) or not isinstance(data.get("prompt"), str) or hooklib.role(data) != "dispatcher":
        return ""
    import dispatch_core as core
    import replies
    paths = core.Paths()
    if core.is_off(paths):
        return ""
    taken = replies.take(paths, data["prompt"])
    return replies.told(taken) if taken else ""


if __name__ == "__main__":
    try:
        said = main()
    except Exception as e:  # noqa: BLE001 — the prompt goes on, but the dispatcher knows that nothing was done for it
        said = f"The cards of the page were not compared with this message ({type(e).__name__}: {e}). If it answers a card, take that card off yourself."
    if said:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": said}}))
