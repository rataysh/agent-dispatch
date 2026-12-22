"""`<state>/reports/<run>.md`: the agent's own report and, under it, its last message.

Two write there: the agent (a detailed report, on request) and the hook that keeps the last message of a finished run. The second must not
take the place of the first: only the part after MARK is replaced.
"""
from __future__ import annotations

from pathlib import Path

MARK = "<!-- the agent's last message, kept automatically -->"


def keep(path: Path, message: str) -> None:
    message = message.strip()
    try:
        own = path.read_text(encoding="utf-8").split(MARK)[0].strip()
    except OSError:
        own = ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{own}\n\n{MARK}\n{message}\n" if own and own != message else f"{MARK}\n{message}\n", encoding="utf-8")
