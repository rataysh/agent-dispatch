"""Waiting is not hanging. An agent that says what it waits for and until when, or whose turn is over while its background work goes on, is left alone. A real silence
first gets a reminder into the agent's own terminal; the dispatcher is woken only when that has no answer, once per silence.

Of 59 marks "silent" in a week 51 were an ordinary end of a turn: each woke the dispatcher and hurried the agent for nothing.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import os
import re
from pathlib import Path

SILENT_MIN = 12  # minutes of silence of a working agent; UML_SILENT_MIN overrides
IDLE_SILENT_MIN = 60  # the same for an agent that waits for its own timer or background work: they may never end
ANSWER_MIN = 5  # to answer the reminder, and to wake up after the named time
LONGEST = 24 * 3600  # a promise further away is not believed: it would switch the watch off
FILES_MIN = 60  # so much longer than usual do changing files alone count as life: the log of a forgotten server changes for ever
FILES = 60_000  # of a copy looked at in one go
SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__"}
FORM = "waits_for: <what> until <HH:MM | YYYY-MM-DD HH:MM>"
UNTIL = re.compile(r"\S.*?\buntil\s+(?:(\d{4}-\d\d-\d\d)[ T])?(\d{1,2}:\d\d)\b", re.I)
REMINDER = ("A reminder from the watcher, nobody wrote it: no trace of you for {quiet} min. Work goes on — go on with it. You wait for something — write it into the status, "
            "`waits_for: <what> until <time>`, and until then nobody asks. Hung — stop it and go on with `next`.")


def until(text, written: float) -> float | None:
    """The time in `waits_for`, seconds; None — it is not there. Without a date it is the one nearest to the writing of the status: 00:10 written at 23:50 is tomorrow."""
    m = UNTIL.match(str(text or "").strip())
    if not m:
        return None
    try:
        day = dt.date.fromisoformat(m[1]) if m[1] else dt.datetime.fromtimestamp(written).date()
        at = dt.datetime.combine(day, dt.time(*map(int, m[2].split(":"))))
        if not m[1] and at.timestamp() < written - LONGEST / 2:
            at += dt.timedelta(days=1)
        return at.timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def promised(paths, run_id: str, st: dict) -> float | None:
    """Until when the agent asked to be left alone. A message sent after that status is new work: the promise is over."""
    import dispatch_core as core
    try:
        written = (paths.status / f"{run_id}.md").stat().st_mtime
    except OSError:
        return None
    at = until(st.get("waits_for"), written)
    if at is None or at > written + LONGEST or core.read_json(paths.sent / f"{run_id}.json", 0) > written:
        return None
    return at


def limit(paths, run_id: str, st: dict, agent: dict) -> int | None:
    """Minutes of silence before a reminder; None — silence is expected: the person's answer is awaited, and the question itself wakes."""
    import dispatch_core as core
    try:
        least = max(1, int(os.environ.get("UML_SILENT_MIN") or SILENT_MIN))
    except ValueError:
        least = SILENT_MIN
    asked = not core.is_none(st.get("needs_owner"))
    rests = core.rests(paths, run_id, st)
    if rests and asked and core.said_state(st) not in ("active", "done"):
        return None
    # it asked and went on by itself (active): the question has woken once, a hang after it has not; done and silent becomes "done" by itself (settled_state)
    return max(least, IDLE_SILENT_MIN) if agent.get("parked") or rests and core.said_state(st) != "done" else least


def touched(folder, since: float) -> float:
    """The time of a file in the copy changed after `since`, 0 — none. Background work leaves such traces: a build, a render, a helper's edits."""
    left = FILES
    for at, dirs, files in os.walk(folder or os.devnull):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in files:
            left -= 1
            with contextlib.suppress(OSError):
                if (when := os.lstat(os.path.join(at, name)).st_mtime) > since:
                    return when
        if left < 0:
            break
    return 0


def silence(paths, run: dict, st: str, agent: dict | None, seen: dict, now: float, nudge=None) -> str | None:
    """The event for the dispatcher or None. seen: `silent` — runs already told about, `nudged` — when the last reminder or event was, `files` — the last trace in the copy."""
    import dispatch_core as core
    rid, told = run["run_id"], seen.setdefault("silent", [])
    if run.get("machine"):
        import machines
        if machines.away(paths.state, run, now):
            return None  # it is the computer that is silent: machines.events tells about it
    nudged, files = seen.setdefault("nudged", {}), seen.setdefault("files", {})
    words = core.read_status(paths, rid)
    bound = limit(paths, rid, words, agent) if st == "working" and agent else None
    trace, late = core.last_mark(paths, run, agent) if bound else 0, promised(paths, rid, words)
    by_files = bool(bound) and now - max(trace, min(late or 0, now)) < (bound + FILES_MIN) * 60
    mark = max(trace, min(files.get(rid, 0), now)) if by_files else trace
    asked = nudged.setdefault(rid, now) if rid in told else nudged.get(rid)
    if not mark or asked and mark > asked:  # alive again: the next silence is a new one
        nudged.pop(rid, None)
        told[:] = [x for x in told if x != rid]
        asked = None
    if not mark:
        files.pop(rid, None)
        return None
    if rid in told:
        return None
    quiet = int((now - mark) // 60)
    missed = bool(late) and mark < late  # the named time is over and nothing has moved since
    if asked:
        early = now - asked < ANSWER_MIN * 60
    else:
        early = now < late + ANSWER_MIN * 60 if missed else bool(late) and now < late or quiet < bound
    if early:
        return None
    since = max(mark, asked or 0, late if missed else now - bound * 60)
    if by_files and (fresh := (max(0.0, at) if (at := machines.stirred(paths.state, run)) > since else 0.0) if run.get("machine") else touched(run.get("worktree"), since) or touched((run.get("plain") or {}).get("path"), since)):
        files[rid] = fresh
        nudged.pop(rid, None)
        return None
    if not asked and nudge:
        try:
            nudge(rid, REMINDER.format(quiet=quiet))
            nudged[rid] = now
            return None
        except core.DispatchError:
            pass  # the message does not go: the dispatcher learns at once
    nudged[rid] = now
    told.append(rid)
    waited = "" if core.is_none(words.get("waits_for")) else f", waited for: {core.clip(words['waits_for'], 100)}"
    return (f"{rid} ({run['project']}): silent for {quiet} min{waited}{', did not answer a reminder' if asked else ''} — hangs or waits for nothing; "
            f"look at its terminal, then: dispatch send {rid} \"Status? Go on with next from the status.\"")
