"""Items of the backlogs whose date has passed: for `dispatch backlog` and the page.

The date is a field of its own in the item, `due: 2026-12-30`: a date told in a story about the past is not one.
Otherwise a promised day passes in a file nobody opens.
"""
from __future__ import annotations

import datetime as dt
import re
import time
from pathlib import Path

import backlog

FIELD = re.compile(r"(?<![\w-])due\**:\**\s*(\d{4}-\d\d-\d\d)(?!\d)", re.I)
KEPT = 600.0  # seconds: the page is drawn every few seconds, the backlogs of all projects are not read so often
known: dict[Path, tuple[float, dt.date, list[dict]]] = {}


def date_of(text: str) -> dt.date | None:
    if not (found := FIELD.search(text)):
        return None
    try:
        return dt.date.fromisoformat(found[1])
    except ValueError:
        return None


def passed(text: str, today: dt.date) -> list[tuple[str, dt.date]]:
    """[(the item's name, its date)], the oldest first; the day itself has not passed yet."""
    items: list[list[str]] = []
    fenced = open_ = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif fenced:
            continue
        elif found := backlog.ITEM.match(line):
            items.append([found[1]])
            open_ = True
        elif line.startswith("#"):
            open_ = False
        elif open_:
            items[-1].append(line.strip())
    out = [(backlog.title(FIELD.sub("", name_of(lines)).strip(" ()·—-")), at) for lines in items if (at := date_of("\n".join(lines))) and at < today]
    return sorted(out, key=lambda x: x[1])


def name_of(lines: list[str]) -> str:
    """The item without its nested ones and its later paragraphs, as backlog.parse takes it."""
    end = next((n for n, line in enumerate(lines) if n and (not line or backlog.ITEM.match(line))), len(lines))
    return " ".join(lines[:end])


def shown(hub: Path, now: float) -> list[dict]:
    """For the page. Only what is on this computer already: no network."""
    import dispatch_core as core
    import repos
    today = dt.date.fromtimestamp(now)
    at, day, out = known.get(hub, (None, None, []))
    if at is not None and day == today and time.monotonic() - at < KEPT:
        return out
    sh, out = core.Shell(), []
    try:
        homes = repos.table(hub)
    except repos.Broken:
        homes = {}
    for project in ["hub", *sorted({*backlog.projects(sh, hub), *homes})]:
        try:
            text = backlog.read(sh, hub, project, homes.get(project), fresh=False)
        except (OSError, core.DispatchError):
            continue
        out += [{"project": project, "title": title, "due": f"{date:%Y-%m-%d}"} for title, date in passed(text or "", today)]
    out.sort(key=lambda it: it["due"])
    known[hub] = (time.monotonic(), today, out)
    return out
