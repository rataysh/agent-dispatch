"""Backlogs of the projects and the hub: reading docs/backlog.md and a short summary. Read only.

A backlog is plain Markdown: "## " is a section, a top-level item ("- ", "* ", "1. ") is a task, its name is the bold
beginning or the first sentence. Nested items and explanations do not go into the summary. A bold beginning of the intro
("**Postponed…**") is about the whole file and is printed under the title.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import problems  # noqa: E402
import repos  # noqa: E402
import workshop  # noqa: E402

FILE = "docs/backlog.md"
TITLE_LEN = 110
ITEM = re.compile(r"(?:[-*+]|\d+[.)])\s+(.+)")
NESTED = re.compile(r"\s+(?:[-*+]|\d+[.)])\s")
BOLD = re.compile(r"\*\*(.+?)\*\*\s*(.*)", re.S)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=(\S))")


def plain(text: str) -> str:
    """Without markup: a link is its text, no ** and `."""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return " ".join(re.sub(r"\*\*|`", "", text).split())


def first_sentence(text: str) -> str:
    """Up to an end mark followed by a capital letter of any alphabet, a quote or markup."""
    end = next((m for m in SENTENCE_END.finditer(text) if m[1].isupper() or m[1] in "«“\"[*(`"), None)
    return text[:end.start()] if end else text


def title(text: str) -> str:
    """An item's name: the bold beginning (with a colon — and the sentence after it) or the first sentence."""
    bold = BOLD.match(text)
    lead, rest = bold.groups() if bold else ("", text)
    if not bold or lead.rstrip().endswith(":"):
        lead = f"{lead} {first_sentence(rest)}"
    out = plain(lead).rstrip(" .:")
    return out if len(out) <= TITLE_LEN else out[: TITLE_LEN - 1].rstrip() + "…"


def parse(text: str) -> dict:
    """{name, note, sections: [(section, [item name])]}; items before the first section go into one without a name."""
    name, intro, sections = "", [], []
    item: list[str] | None = None  # lines of the open item: a name may wrap
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced, item = not fenced, None
            continue
        if fenced:
            continue
        found = ITEM.match(line)
        if line.startswith("#"):
            item = None
            if line.startswith("## "):
                sections.append((plain(line[3:]), []))
            elif line.startswith("# ") and not name:
                name = plain(line[2:])
        elif found:
            if not sections:
                sections.append(("", []))
            item = [found.group(1)]
            sections[-1][1].append(item)
        elif not line.strip() or NESTED.match(line):
            item = None
        elif item is not None:
            item.append(line.strip())
        elif not sections:
            intro.append(line.strip())
    note = BOLD.match(" ".join(intro))
    return {"name": name, "note": plain(note.group(1)) if note else "",
            "sections": [(s, [title(" ".join(i)) for i in items]) for s, items in sections]}


def projects(sh, hub: Path) -> list[str]:
    """Folders of projects/ on disk and in git: a sparse copy does not have other projects on disk."""
    names = {p.name for p in (hub / "projects").glob("*") if p.is_dir() and not p.name.startswith(".")}
    code, out, _ = sh.run(["git", "ls-tree", "-d", "--name-only", "HEAD", "projects/"], cwd=hub)
    if code == 0:
        names |= {line.rsplit("/", 1)[-1] for line in out.splitlines() if line.strip()}
    return sorted(names)


def read(sh, hub: Path, project: str, home: repos.Home | None = None, fresh: bool = True) -> str | None:
    if home and not home.guest:  # a guest's backlog is in the workshop, like those of its own projects
        if fresh:
            sh.git(home.clone, "fetch", "--quiet", "origin", home.main, timeout=20)  # no network — what is already known
        return repos.show(home, home.at(FILE))
    rel = FILE if project == "hub" else f"projects/{project}/{FILE}"
    if (hub / rel).is_file():
        return (hub / rel).read_text(encoding="utf-8", errors="replace")
    code, out, _ = sh.run(["git", "show", f"HEAD:{rel}"], cwd=hub)
    return out if code == 0 else None


def debts(hub: Path, homes: dict[str, repos.Home], known: list[str]) -> dict[str, list[str]]:
    """{project: its problems without a protection} from the workshop, the repositories of the projects and the common journal of the state folder."""
    sources, seen = [("hub", problems.journal(hub, "HEAD"))], set()
    for home in homes.values():
        if home.clone in seen or home.guest:
            continue
        seen.add(home.clone)
        mine = [h.project for h in homes.values() if h.clone == home.clone]
        sources.append((mine[0] if len(mine) == 1 else f"{home.repo} (the common journal)", problems.journal(home.clone, home.tip)))
    common = workshop.state_dir(hub=hub) / "problems"
    sources.append(("hub", {p.name: p.read_text(encoding="utf-8", errors="replace") for p in common.glob("*.md")}))
    return problems.open_ones(sources, set(known))


def lines(project: str, text: str | None, debts: list[str] = (), today: dt.date | None = None) -> list[str]:
    import due
    owed = [f"Problems without a protection: {len(debts)}", *debts] if debts else []
    if text is None:
        return [f"## {project} · no backlog", *owed]
    data = parse(text)
    out = [f"## {project}" + (f" · {data['name']}" if data["name"] else "")]
    if data["note"]:
        out.append(data["note"])
    for section, items in data["sections"]:
        out.append(f"{section or 'No section'}: " + (str(len(items)) if items else "empty"))
        out += [f"  - {i}" for i in items]
    late = due.passed(text, today or dt.date.today())
    if late:
        out += [f"The date has passed: {len(late)}", *(f"  - {at} · {name}" for name, at in late)]
    return out + owed


def summary(sh, hub: Path, project: str | None = None) -> list[str]:
    try:
        homes, wrong = repos.table(hub), []
    except repos.Broken as e:  # our own backlogs are readable without the list of others too
        homes, wrong = {}, [f"Projects from other repositories are not shown: {e}"]
    known = ["hub", *sorted({*projects(sh, hub), *homes})]
    if project and project not in known:
        raise LookupError("\n".join([f"no project {project}; there are: {', '.join(known)}", *wrong]))
    blocks = [(p, read(sh, hub, p, homes.get(p))) for p in ([project] if project else known)]
    owed = debts(hub, homes, known)
    blocks += [(p, None) for p in owed if p not in known and not project]
    blocks.sort(key=lambda b: b[1] is None and b[0] not in owed)  # projects without a backlog go last
    out: list[str] = [*wrong]
    for p, text in blocks:
        out += ([""] if out and (text is not None or p in owed) else []) + lines(p, text, owed.get(p, ()))
    return out
