"""The journals of other chats are closed to a Claude researcher by the system, not by the text of its command: `reader-shell` runs
every command under these rules of the macOS sandbox, so a script it starts cannot open them either.

Only reading of journals is closed; the network, writing and browsers stay as they were. The sandbox of Claude Code itself is not used:
no browser starts in it (it may not register its Mach service), and a researcher looks at its pages. On Linux there is only read-guard.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import closed_places

OWN = Path(__file__).resolve().parent / "reader-shell"


def quoted(path) -> str:
    return json.dumps(os.path.realpath(path), ensure_ascii=False)


def rules(brief: Path, state: Path) -> str:
    """The last matching rule wins: closed, then the chat's own, then what the task names. A whole folder of journals is not opened by a mention."""
    folders = [Path(os.path.realpath(p)) for p in closed_places.chat_folders()]
    files = [Path(os.path.realpath(p)) for p in closed_places.chat_files()]
    saved = Path(os.path.realpath("/tmp")) / f"claude-{os.getuid()}"  # /tmp/claude-<user>/<project>/<chat>/…, as in closed_places.other_chat
    named = [p for p in map(os.path.realpath, closed_places.named_in(brief, state)) if Path(p) in files or any(f in Path(p).parents for f in folders)]
    journals = quoted(folders[-1])
    lines = ["(version 1)", "(allow default)",
             # these two need root's rights and do not start in a sandbox at all; they read no files for the caller
             '(allow process-exec* (with no-sandbox) (literal "/bin/ps") (literal "/usr/bin/top"))',
             "(deny file-read* file-write-unlink file-link",
             *(f"  (subpath {quoted(p)})" for p in folders), *(f"  (literal {quoted(p)})" for p in files),
             f'  (regex (string-append "^" (regex-quote {quoted(saved)}) "/-[^/]+/[^/]+/")))',
             "(allow file-read* file-write-unlink file-link",
             f'  (regex (string-append "^" (regex-quote {journals}) "/[^/]+/" (param "CHAT") "(/|[.]jsonl$)"))',
             f'  (regex (string-append "^" (regex-quote {quoted(saved)}) "/-[^/]+/" (param "CHAT") "/")))',
             *(f"(allow file-read* (subpath {quoted(p)}))" for p in named)]
    return "\n".join(lines) + "\n"


def environment(run: dict, folder: Path) -> dict[str, str]:
    """Variables for the start of this run; empty when it is not a Claude researcher or not a Mac. folder — where the rules are kept."""
    if run["role"] != "research" or run.get("agent", "claude") != "claude" or sys.platform != "darwin":
        return {}
    out = folder / f"{run['run_id']}-reader.sb"
    out.write_text(rules(Path(run["brief"]), Path(run["status_file"]).parent.parent), encoding="utf-8")
    copy = Path(run["worktree"]) / "tools/dispatch/reader-shell"  # like the hooks: the plugin's own folder may be gone after an update
    return {"UML_READER_RULES": str(out), "CLAUDE_CODE_SHELL_PREFIX": str(copy if copy.is_file() else OWN)}
