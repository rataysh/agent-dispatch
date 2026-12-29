"""What a researcher does not read, so that its opinion is its own, and what its task opens. For the sandbox of Codex (agents.py), the guard of Claude (read-guard.py) and the rules its commands run under (reader_shell.py)."""
from __future__ import annotations

import os
import re
from pathlib import Path

CLOSED = ("briefs", "reports", "status", "runs", "terms", "plans", "validation", "problems")  # of the state folder, even if not there yet


def homes() -> tuple[Path, Path]:
    """Where Codex and Claude Code keep their files."""
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"), Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def chat_folders() -> list[Path]:
    """The recorded chats of the programs; those of Claude Code are the last."""
    codex, claude = homes()
    return [codex / "sessions", Path.home() / ".gemini/antigravity-cli/brain", claude / "projects"]


def chat_files() -> list[Path]:
    return [home / "history.jsonl" for home in homes()]


def closed_folders(state: Path) -> list[Path]:
    """What a researcher does not read: the state folder but for the working copy of the tool and the loaded public pages (tools/fetch), and the recorded chats of the programs."""
    others = sorted({*CLOSED, *(p.name for p in state.iterdir() if p.is_dir())} - {"core", "pages"})
    return [*(state / n for n in others), *chat_folders()]


SERVICE = ("asks.json", "requests.json", "dispatcher.json", "cleanup.json", "watch-seen.json", "watcher.json", "codex-wake.json", "own-work")


def closed_files(state: Path) -> list[Path]:
    """The same among single files: the dispatcher's records and the histories of the programs. Only for the guard of Claude: a file that is not there yet cannot be closed in a sandbox."""
    return [*(state / n for n in SERVICE), *chat_files()]


def other_chat(path: Path, own: set[str]) -> bool:
    """/tmp/claude-<user>/<project>/<chat>/…: saved outputs and notes of a chat that is not this one."""
    root = Path(os.path.realpath("/tmp")) / f"claude-{os.getuid()}"
    part = path.relative_to(root).parts if root in path.parents else ()
    return bool(own) and len(part) > 1 and part[0].startswith("-") and part[1] not in own


def named_in(brief: Path, state: Path) -> list[str]:
    """Files and folders the brief names by a full path: whoever wrote the task wants them read. The state folder itself is not one, a name inside it is."""
    try:
        text = brief.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    text = text.replace("${UML_STATE}", str(state)).replace("$UML_STATE", str(state))
    found = {os.path.normpath(os.path.expanduser(w.rstrip(".,:;"))) for w in re.findall(r"(?<![\w/.~$}])(?:~|/)[^\s`'\"<>()|*]+", text)}
    return sorted(p for p in found if os.path.lexists(p) and Path(p) != state and Path(p) not in state.parents and Path(p) not in Path.home().parents and Path(p) != Path.home())
