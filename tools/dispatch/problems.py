"""Problems the agents wrote down: each says whether its protection is there, so that what is not done stays in sight. A line of the file:

    protection_state: done <test or file> | open | impossible <why>

and, where one journal serves several projects, `project: <name>`; `repeated: <date>` for every time it came back. `dispatch merge` refuses a new record without the first line;
the open ones are in `dispatch backlog`. Before this a protection was a wish in a journal nobody read, and the same trouble cost time again.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, NamedTuple

FOLDER = "work/problems"
FORM = "protection_state: done <test or file> | open | impossible <why>"
FIELD = r"(?mi)^[ \t]*(?:[-*][ \t]+)?[*_`]*{}[*_`]*[ \t]*:[*_`]*[ \t]*(.*?)[*_`]*[ \t]*$"
STATE, PROJECT, REPEATED, PROTECTION = (re.compile(FIELD.format(n)) for n in ("protection_state", "project", "repeated", "protection"))


class Problem(NamedTuple):
    name: str
    title: str
    state: str      # done | open | impossible | "" — an older record or a wrong line
    rest: str       # the named file or the reason
    project: str
    repeats: int
    last: str       # the date of the last time


def read(name: str, text: str) -> Problem:
    line = STATE.search(text)
    word, _, rest = (line[1] if line else "").partition(" ")
    head = next((x.lstrip("# ").strip() for x in text.splitlines() if x.strip() and not re.match(r"[\w ]+:", x)), name)
    again = [m[1] for m in REPEATED.finditer(text)]
    owner = PROJECT.search(text)
    return Problem(name, head, word.strip(".,;`*").lower() if re.match(r"(?i)(done|open|impossible)\b", word) else "", rest.strip(" -—:"),
                   owner[1].strip("` ").lower() if owner else "", len(again), max([d[:10] for d in again] + [name[:10]]))


def wrong(text: str, exists: Callable[[str], bool]) -> str | None:
    """Why this record is not good enough, or None."""
    p = read("", text)
    if not p.state:
        return f"no line `{FORM}`"
    if p.state == "impossible" and not p.rest:
        return "impossible — and why? A rule in words only where code cannot check"
    if p.state == "done":
        named = re.split(r"\s|::|:\d", p.rest.replace("`", "").strip())[0].rstrip(".,;")
        if not named:
            return "done — by which test or file?"
        if named.startswith(("/", "~")) or ".." in Path(named).parts or not exists(named):
            return f"done names {named}, and there is no such file: a path from the root of the repository; not made yet — `open`"
    return None


def of_report(text: str, exists: Callable[[str], bool]) -> str | None:
    """A researcher's journal is its report: every Protection line there has a state after it."""
    marks = list(PROTECTION.finditer(text))
    for i, m in enumerate(marks):
        if why := wrong(text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)], exists):
            return f"\"{m[0].strip()[:60]}\": {why}"
    return None


def require(records: dict[str, str], exists: Callable[[str], bool]) -> str | None:
    """The records of a run {path: text} → why it cannot end."""
    bad = [f"{path}: {why}" for path, text in records.items() if (why := wrong(text, exists))]
    return f"a problem is written down, but not what became of its protection — {'; '.join(bad[:3])}{f' and {len(bad) - 3} more' if len(bad) > 3 else ''}" if bad else None


def of_branch(sh, wt, trunk: str, since: str | None = None) -> str | None:
    """The records a branch adds or changes. Older ones it does not touch are not its debt."""
    code, out, err = sh.git(wt, "diff", "-z", "--name-only", "--no-renames", "--diff-filter=AM", since or trunk, "HEAD", "--", FOLDER)
    if code != 0:
        return f"cannot read the changes of the branch: {err.strip()[:200]}"
    names = [n for n in out.split("\0") if n.endswith(".md") and not n.endswith("/README.md")]
    return require({n: sh.git(wt, "show", f"HEAD:{n}")[1] for n in names}, lambda path: sh.git(wt, "cat-file", "-e", f"HEAD:{path}")[0] == 0)


def of_folder(state: Path, folder: Path, project: str, since: float) -> str | None:
    """A project without a journal of its own writes into the common one: the records made since the start, that name this project."""
    out = {}
    for path in sorted((state / "problems").glob("*.md")):
        if path.stat().st_mtime < since:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        owner = read(path.name, text).project
        if owner == project:  # without a project it may be another agent's: unnamed()
            out[str(path)] = text
    return require(out, lambda name: (folder / name).exists())


def unnamed(state: Path, since: float) -> list[str]:
    """Records of the common journal made since the start that do not say whose they are: they are named, not refused — another agent may be writing there."""
    return [p.name for p in sorted((state / "problems").glob("*.md")) if p.stat().st_mtime >= since and not read(p.name, p.read_text(encoding="utf-8", errors="replace")).project]


def journal(root: Path, tip: str) -> dict[str, str]:
    """{name: text} of the records in a repository's main branch; no such branch — of its folder."""
    import repos
    done = repos.git(root, "ls-tree", "-z", "--name-only", tip, f"{FOLDER}/")
    if done.returncode != 0:
        return {p.name: p.read_text(encoding="utf-8", errors="replace") for p in (root / FOLDER).glob("*.md") if p.name != "README.md"}
    names = [n for n in done.stdout.split("\0") if n.endswith(".md") and not n.endswith("/README.md")]
    return {n.rpartition("/")[2]: repos.git(root, "show", f"{tip}:{n}").stdout for n in names}


def open_ones(sources: list[tuple[str, dict[str, str]]], known: set[str]) -> dict[str, list[str]]:
    """{project: lines}. sources — [(whose journal, records)]; a record without a project belongs to the journal's owner. What came back most often is on top."""
    found: dict[str, list[Problem]] = {}
    for owner, records in sources:
        for name, text in records.items():
            p = read(name, text)
            if p.state == "open":
                found.setdefault(p.project if p.project in known else owner, []).append(p)
    return {owner: [f"  - {p.title}" + (f" · came back {p.repeats} time{'s' if p.repeats > 1 else ''}, last {p.last}" if p.repeats else "") + f" · {p.name}"
                    for p in sorted(sorted(rows, key=lambda p: p.last, reverse=True), key=lambda p: -p.repeats)] for owner, rows in found.items()}
