#!/usr/bin/env python3
"""PreToolUse(Write|Edit|MultiEdit|NotebookEdit) hook — a key or a password does not get into a file.

Only the text being added is read: new content, new strings, the "+" lines of a patch. Two kinds of finds:
- KEYS (tools/dispatch/secret_search.py) — formats of known services; the format alone is enough;
- a value given to a password-like name (NAMED). The bare old spelling (``password = …``) is caught as it stands; a
  quoted, prefixed or annotated name (``"password": …``, ``DB_PASSWORD=…``) — when the value is not a plain word.
Stand-ins (``<token>``, ``your-key``, ``$NAME``) and reading from the environment or a function pass; a spare
value next to the reading (``getenv("X", "…")``) does not.
False alarm — a regular expression for the line in secret-guard.allow; a broken expression is skipped with a warning, the
rest keeps working. What Bash writes is caught by `dispatch merge`: it looks through the commits of the branch (gates.py).
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402
from secret_search import ALLOW, allowed, finds  # noqa: E402

SHOWN = 10


def added(data: dict) -> list[str]:
    """Texts the call adds to files."""
    tool, inp = data.get("tool_name"), data.get("tool_input")
    if not isinstance(inp, dict):
        return []
    if tool == "MultiEdit":
        edits = inp.get("edits")
        texts = [e.get("new_string") for e in (edits if isinstance(edits, list) else []) if isinstance(e, dict)]
    elif tool == "apply_patch":
        patch = inp.get("command")
        texts = ["\n".join(line[1:] for line in patch.splitlines() if line.startswith("+"))] if isinstance(patch, str) else []
    else:
        texts = [inp.get({"Write": "content", "Edit": "new_string", "NotebookEdit": "new_source"}.get(tool, ""))]
    return [t for t in texts if isinstance(t, str) and t]


def decide(data: dict) -> str | None:
    texts = added(data)
    if not texts:
        return None
    allow = allowed()
    found = [f for text in texts for f in finds(text, allow)]
    if not found:
        return None
    more = f"; and {len(found) - SHOWN} more" if len(found) > SHOWN else ""
    return (f"looks like a secret, the file is not written: {'; '.join(found[:SHOWN])}{more}. Put a placeholder (\"<token>\") or read it "
            f"from the environment. Not a secret — add an expression for this line to .claude/hooks/{ALLOW.name}; do not switch the hook off")


def main() -> int:
    return hooklib.run_hook("secret-guard", decide)


if __name__ == "__main__":
    sys.exit(main())
