"""Has the person trusted a folder in the agent's program. The records are only read: the person answers the program's own question.

An agent starts in a terminal nobody looks at: a trust screen there would hang it, so we ask before the start.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
from pathlib import Path


def claude_record() -> Path:
    folder = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(folder) / ".claude.json" if folder else Path.home() / ".claude.json"


def in_claude(folder: Path) -> bool:
    try:
        known = json.loads(claude_record().read_text(encoding="utf-8")).get("projects") or {}
    except (OSError, ValueError, AttributeError):
        known = {}
    # Inside a trusted folder Claude Code asks nothing and writes no record. A yes to the home folder itself holds for one session only: it does not count.
    home = {Path.home(), Path(os.path.realpath(Path.home()))}
    rows = [known.get(str(p)) for start in {Path(folder), Path(os.path.realpath(folder))} for p in (start, *start.parents) if p == start or p not in home]
    return any(isinstance(r, dict) and r.get("hasTrustDialogAccepted") is True for r in rows)


def in_codex(folder: Path) -> bool:
    """`[projects."<folder>"]` with trust_level = "trusted" in Codex's config.toml. Read by lines: Python 3.10 has no TOML."""
    try:
        text = (Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml").read_text(encoding="utf-8")
    except OSError:
        return False
    here, names = False, {str(folder), os.path.realpath(folder)}
    for line in text.splitlines():
        if line.lstrip().startswith("["):
            m = re.fullmatch(r"""\s*\[projects\.(["'])(.+)\1\]\s*(?:#.*)?""", line)
            here = bool(m and m[2] in names)
        elif here and re.match(r"""\s*trust_level\s*=\s*["']trusted["']""", line):
            return True
    return False


def codex_chat() -> bool:
    return bool(os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_SESSION_ID"))


def program() -> str:
    """Which program the person works in: the chat that calls us, otherwise the one that is installed; both — Claude."""
    if os.environ.get("CLAUDE_CODE_SESSION_ID"):
        return "claude"
    return "codex" if codex_chat() or not shutil.which("claude") and shutil.which("codex") else "claude"


def missing(folder: Path, agent: str = "claude") -> str:
    """'' — trusted; otherwise what the person does once."""
    if agent == "antigravity" or (in_codex if agent == "codex" else in_claude)(folder):
        return ""  # antigravity gets the folder as trusted in its own settings of the run
    program, answer = ("Codex", "Yes, continue") if agent == "codex" else ("Claude Code", "Yes, I trust this folder")
    return (f"is not trusted yet in {program}. The owner does this once: `cd {shlex.quote(str(folder))} && {agent}`, answer \"{answer}\", "
            "leave (/exit) — and repeat the start")
