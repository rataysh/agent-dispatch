"""The owner's requests from the talk: the dispatcher's working list. A request stays here until it has an outcome."""
from __future__ import annotations

import time

import dispatch_core as core

STALE_SEC = 24 * 3600
OUTCOMES = {"started": "started", "backlog": "in the backlog", "refused": "refused by the owner", "done": "done"}


def load(paths) -> dict:
    path = paths.state / "requests.json"
    if not path.exists():
        return {"next": 1, "items": []}
    data = core.read_json(path, None)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise core.DispatchError(f"cannot read the list of requests: {path}")  # do not overwrite it silently
    return data


def add(paths, text: str, now: float | None = None) -> int:
    text = " ".join(text.split())
    if not text:
        raise core.DispatchError("the request is empty")
    with core.file_lock(paths.state / "requests.lock"):
        data = load(paths)
        number = data["next"]
        data["items"].append({"n": number, "text": text, "at": time.time() if now is None else now})
        core.write_json(paths.state / "requests.json", {**data, "next": number + 1})
    return number


def require(data: dict, number: int) -> dict:
    for item in data["items"]:
        if item["n"] == number:
            return item
    raise core.DispatchError(f"no open request {number}: `dispatch request`")


def close(paths, number: int, outcome: str, run: str | None = None) -> str:
    """There is an outcome — the request leaves the list: a run or the backlog carries it on."""
    if outcome == "started":
        if not run:
            raise core.DispatchError(f"which run does it? `dispatch request {number} --started <run>`")
        core.load_run(paths, run)
    with core.file_lock(paths.state / "requests.lock"):
        data = load(paths)
        item = require(data, number)
        data["items"].remove(item)
        core.write_json(paths.state / "requests.json", data)
    return f"request {number} — {OUTCOMES[outcome]}: {item['text']}"


def rows(paths, stale_only: bool = False, now: float | None = None) -> list[str]:
    now = time.time() if now is None else now
    out = []
    for item in load(paths)["items"]:
        age = now - item["at"]
        if age >= STALE_SEC or not stale_only:
            out.append(f"- {item['n']} · {item['text']} · {int(age // 3600)} h")
    return out


def stale(paths) -> list[str]:
    """For status and recover: a broken list is a line, not a failure of the whole command."""
    try:
        return rows(paths, stale_only=True)
    except core.DispatchError as e:
        return [f"- {e}"]


def command(paths, text: str, run: str | None, outcome: str | None) -> str:
    """`dispatch request`: no words — the list, words — record, a number with an outcome — close."""
    if run:
        outcome = "started"
    if outcome:
        if not text.isdigit():
            raise core.DispatchError("an outcome is given to a request number: `dispatch request 3 --done`")
        return close(paths, int(text), outcome, run)
    if text:
        return f"recorded: request {add(paths, text)}"
    return "\n".join(rows(paths)) or "No requests without an outcome."
