"""Reports of other runs and records of problems a task names in short, `reports/<name>.md`: where they are, and what the agent will not see.

They lie in the state folder, and the agent works elsewhere: a short name led nowhere, and a researcher's guard opens only what its brief names by a full path
(closed_places.named_in). Exactly the named files are opened: the rest stays closed, a researcher's opinion is its own.
"""
from __future__ import annotations

import re
from pathlib import Path

FOLDERS = ("reports", "problems")
RUN = re.compile(r"(?<![\w/.-])[a-z][\w-]*-\d{4}-\d{6}(?:-[a-z]\w*)?(?![\w.-]*\.md)(?![\w-])")
MOST = 300_000  # characters sent to another computer with the task


def find(state: Path, text: str) -> tuple[list[Path], list[str]]:
    """(files that are there, short names that lead to no file)."""
    found, lost = [], []
    for m in re.finditer(rf"(?<![\w/.~$}}-])(?:(?:{re.escape(str(state))}|\$\{{?UML_STATE\}}?)/)?({'|'.join(FOLDERS)})/([\w.-]*\w)?", text):
        folder, name = state / m[1], m[2] or ""
        path = next((p for p in (folder / name, folder / f"{name}.md") if name and p.is_file()), None)
        if path:
            found.append(path)
        else:
            lost.append(f"{m[1]}/{name}")
    return list(dict.fromkeys(found)), list(dict.fromkeys(lost))


def mentioned(state: Path, text: str) -> list[Path]:
    """Reports of the runs named only by their number."""
    return [p for p in dict.fromkeys(state / "reports" / f"{m[0]}.md" for m in RUN.finditer(text)) if p.is_file()]


def for_brief(state: Path, text: str, role: str) -> str:
    """A line of the brief. A researcher gets only what is named as a file: a run may be named for it to be judged afresh."""
    files = find(state, text)[0] + (mentioned(state, text) if role != "research" else [])
    return f"- Named in the task: {', '.join(f'`{p}`' for p in dict.fromkeys(files))}.\n" if files else ""


def warnings(state: Path, text: str, role: str) -> list[str]:
    """For whoever starts the run."""
    found, lost = find(state, text)
    out = [f"the task names {', '.join(lost)}: no such file in {state}, the agent will not see it"] if (lost := [x for x in lost if role == "research" or not x.endswith("/")]) else []
    shut = [p.stem for p in mentioned(state, text) if p not in found] if role == "research" else []
    if shut:
        out.append(f"the task mentions {', '.join(shut)}, and a researcher does not read other agents' reports")
    return out + ["to open them, name each file in the task: reports/<name>.md or problems/<name>.md"] if out and role == "research" else out


def attached(state: Path, text: str) -> str:
    """The task for another computer, which has no such files: with their text."""
    left = MOST
    for path in find(state, text)[0]:
        body = path.read_text(encoding="utf-8", errors="replace")
        text += f"\n\n## {path.parent.name}/{path.name}, as it is on the main computer\n\n{body[:left]}" + ("\n\n(cut here: too long)" if len(body) > left else "")
        left = max(0, left - len(body))
    return text
