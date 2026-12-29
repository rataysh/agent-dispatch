#!/usr/bin/env python3
"""Stop + UserPromptSubmit hook — a launched agent does not end a turn without a fresh, honest status.

Why: the dispatcher reads only status files (tools/dispatch/CONTRACT.md, ``status/<run>.md``,
lines ``state:`` and ``next:``). A lead that forgets to rewrite it looks idle or stale and the
owner's "Waiting for you" list lies. For ``UML_ROLE`` lead and worker (a worker needs ``next`` too: recall.py
prints it after compaction):

- ``UserPromptSubmit``: remembers when the turn started (a small stamp file per session in
  ``$UML_STATE/turns``, ``UML_TURN_DIR`` overrides);
- ``Stop``: if ``$UML_STATUS`` is missing, has no ``state:``/``next:`` line, or was not
  written since the turn started — blocks the end of the turn once with a request to update
  it. ``stop_hook_active`` (the second stop after our block) always passes, so no loop.

- ``needs_owner`` must be ``<decision> · <options> · <recommendation>`` or ``do: <step>`` — the
  dispatcher turns it into "go N: <recommendation>";
- a researcher's ``state: done`` needs a non-empty ``$UML_REPORT``;
- a lead's ``state: done`` needs ``shipped: <commit>``, ``nothing_to_ship: <why>`` or an open
  ``needs_owner``; a named commit must be the one ``dispatch merge`` wrote into the run or be in
  origin/main (a direct push is fine), and its last message needs "not verified: …". The last message of a finished
  lead is kept in ``$UML_STATE/reports/<run>.md``, so the result survives a closed terminal. A report the agent wrote there itself
  stays whole: the message goes under it (tools/dispatch/reports.py).

The words "do", "none" and "not verified" are also known in the languages of the workshop (tools/dispatch/speech.py).
No stamp (hook added mid-session) → only the content is checked. Bad input never blocks.
Test it::

    printf '{"hook_event_name":"Stop","session_id":"s"}' | UML_ROLE=lead UML_STATUS=/tmp/x.md \\
        .claude/hooks/status-gate.py
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402  puts tools/dispatch on the path
import helpers  # noqa: E402
import problems  # noqa: E402
import reports  # noqa: E402
import speech  # noqa: E402
import waits  # noqa: E402

FIELDS = ("state", "next")
LINE = re.compile(r"^\s*([a-z_]+)\s*:[ \t]*(.*)$", re.M)


def stamp_path(env, session: str) -> Path:
    base = Path(env.get("UML_TURN_DIR") or hooklib.state_dir(env) / "turns")
    return base / (re.sub(r"[^A-Za-z0-9._-]", "_", session or "none") + ".start")


def is_none(value: str) -> bool:
    return speech.local().is_none(value)


def content_problem(fields: dict, role: str, message) -> str | None:
    """Honesty of the status: the question to the owner and the claim "done"."""
    need = fields.get("needs_owner", "")
    asks = not is_none(need)
    step = speech.local().owner_step.match(need)
    if asks and not (step and re.match(r"\s*[:·—-]\s*\S", need[step.end():])) \
            and len([p for p in need.split(" · ") if p.strip()]) < 3:
        return ("needs_owner has the wrong form: \"<decision> · <options> · <recommendation>\" joined by \" · \", "
                "or \"do: <the owner's step>\"")
    if not is_none(waits_for := fields.get("waits_for", "")) and not waits.until(waits_for, time.time()):
        return f"waits_for has the wrong form: {waits.FORM}"
    if role == "research" and fields.get("state", "").startswith("done") and not read_text(os.environ.get("UML_REPORT")).strip():
        return f"state: done without a report — write it to {os.environ.get('UML_REPORT')}"
    if role == "research" and fields.get("state", "").startswith("done"):
        roots = [Path(p) for p in (os.environ.get("UML_REPO"), os.environ.get("UML_HUB"), os.getcwd()) if p]
        if why := problems.of_report(read_text(os.environ.get("UML_REPORT")), lambda name: any((r / name).exists() for r in roots)):
            return f"the report, {why}"
    if role != "lead" or not fields.get("state", "").startswith("done"):
        return None
    if is_none(fields.get("shipped", "").split("(")[0]) and is_none(fields.get("nothing_to_ship", "")) and not asks:
        return "state: done without a result — a line shipped: <commit> or nothing_to_ship: <why there is nothing to merge> is needed"
    if why := shipped_problem(fields.get("shipped", ""), os.environ):
        return why
    if isinstance(message, str) and message.strip() and not speech.local().not_verified.search(message):
        return "the last message has no line \"not verified: …\" (everything is verified — write \"not verified: none\")"
    return None


def shipped_problem(shipped: str, env) -> str | None:
    """The commit of ``shipped`` is really in main. What cannot be checked (no record, no git) passes."""
    claim = shipped.split("(")[0]
    if is_none(claim):
        return None
    commits = re.findall(r"\b[0-9a-f]{7,40}\b", claim, re.I) or re.findall(r"\b[0-9a-f]{7,40}\b", shipped, re.I)
    if len(commits) > 1:
        commits = [c for c in commits if not re.fullmatch(r"20\d{6}", c)] or commits  # a date, not a commit
    if not commits:
        return f"shipped: {shipped[:60]} — a commit in main is needed (7 characters or more), not words; nothing to merge — nothing_to_ship: <why>"
    try:
        run = json.loads((hooklib.state_dir(env) / "runs" / f"{env.get('UML_RUN')}.json").read_text(encoding="utf-8"))
        merged = str(run.get("merged") or "").lower()
    except (OSError, ValueError, AttributeError):
        merged = ""

    if not env.get("UML_HUB"):
        return None

    if folder := env.get("UML_PLAIN"):  # an ordinary folder: its own repository, if there is one, not the workshop's; nothing is merged there
        try:
            for sha in commits:
                if subprocess.run(["git", "-C", folder, "rev-parse", "HEAD"], capture_output=True, timeout=10).returncode == 0 and subprocess.run(
                        ["git", "-C", folder, "cat-file", "-e", f"{sha}^{{commit}}"], capture_output=True, timeout=10).returncode != 0:
                    return f"shipped: {sha} — there is no such commit in {folder}; the work is in the folder — nothing_to_ship: <why>"
        except (OSError, subprocess.SubprocessError):
            pass
        return None

    def git(*args) -> int:
        return subprocess.run(["git", "-C", env.get("UML_REPO") or env["UML_HUB"], *args], capture_output=True, timeout=10).returncode

    for sha in (c.lower() for c in commits):
        if len(merged) >= 7 and (merged.startswith(sha) or sha.startswith(merged)):
            continue
        try:
            if git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}") == 0 and git("merge-base", "--is-ancestor", sha, "refs/remotes/origin/main") != 0:
                return f"shipped: {sha} — this commit is not in main: first `dispatch merge`, then done"
        except (OSError, subprocess.SubprocessError):
            return None
    return None


def keep_report(env, message, transcript=None) -> None:
    if not isinstance(message, str) or not message.strip() or not env.get("UML_RUN"):
        return
    reports.keep(hooklib.state_dir(env) / "reports" / f"{env['UML_RUN']}.md", "\n\n".join(x for x in (message.strip(), helpers.line(transcript)) if x))


def problem(status: str, started: float | None, role: str = "lead", message=None) -> str | None:
    """Why the status is not good enough, or None."""
    if not status:
        return "the variable UML_STATUS is empty — the path of the status is in the brief"
    path = Path(status)
    try:
        text = path.read_text(encoding="utf-8")
        mtime = path.stat().st_mtime
    except OSError:
        return f"there is no status file {status}"
    fields = {}
    for m in LINE.finditer(text):
        fields.setdefault(m.group(1), m.group(2).strip())
    missing = [k for k in FIELDS if not fields.get(k)]
    if missing:
        return f"{status} lacks the lines: {', '.join(missing)}"
    if started is not None and mtime < started:
        return f"{status} was not updated in this turn"
    return content_problem(fields, role, message)


def read_text(path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8") if path else ""
    except OSError:
        return ""


def main() -> int:
    env = os.environ
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(data, dict) or env.get("UML_ROLE") not in ("lead", "worker", "research"):
        return 0
    event = data.get("hook_event_name")
    stamp = stamp_path(env, str(data.get("session_id") or env.get("UML_RUN") or ""))
    if event == "UserPromptSubmit":
        try:
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.write_text(str(time.time()))
        except OSError:
            pass
        return 0
    if event != "Stop":
        return 0
    role, message = env["UML_ROLE"], data.get("last_assistant_message")
    if role == "lead" and re.search(r"^\s*state\s*:\s*done", read_text(env.get("UML_STATUS")), re.M):
        try:
            keep_report(env, message, data.get("transcript_path"))
        except OSError:
            pass
    if data.get("stop_hook_active"):
        return 0
    try:
        started = float(stamp.read_text())
    except (OSError, ValueError):
        started = None
    why = problem(env.get("UML_STATUS", ""), started, role, message)
    if why:
        print(json.dumps({"decision": "block", "reason": (
            f"Status not accepted: {why}. Rewrite the whole status file as key: value lines — "
            "updated, state: active|idle|blocked|done, needs_owner: none|<decision · options · recommendation>, "
            "shipped: none|<commit>, nothing_to_ship: <why> (done without a commit), running, next, if you wait: waits_for: <what> until <HH:MM> — "
            "and end the turn.")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
