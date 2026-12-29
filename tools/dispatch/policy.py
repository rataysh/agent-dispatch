"""What a lead may do without the owner: consents ("go"), merging, publishing. The rules are the fields of the card PROJECT.md.

Only the dispatcher writes a consent into a run (`runs/<run>.json`, `approvals`): `dispatch answer N go`,
`dispatch approve`, `dispatch merge --approved`. `dispatch merge` and the hook publish-guard read it.
A consent to publish keeps exact places (`targets`; targets.py reads the words) and opens only them.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import places  # noqa: E402
import repos  # noqa: E402
import targets  # noqa: E402
from cards import always_writable, default_scope, in_scope, is_new, publish_channels, read_card, split_scope  # noqa: E402

UNCLEAR = "it is not clear where to publish"
UNREAD = ("the answer or the question has words this workshop does not know, and one of them may be a condition: ask the person again to type a short "
          "English phrase (\"go, merge\", \"publish to <place>\"), pass it on as typed, never translate; or add the words of their language (`words` in hub.json)")
KINDS = ("merge", "publish")
KIND_NAMES = {"merge": "merge", "publish": "publish"}


def words():
    """The consent words of this workshop: English and those it added."""
    return targets.current().speech


class Refused(Exception):
    """The policy says no; the text is the reason and what to do."""


def is_yes(text: str) -> bool:
    """Full consent: "go", "yes". "yes, but after the release" is a condition and "yes?" is a question, not a consent."""
    return bool(words().yes.match(text or "")) and "?" not in text and not words().limited.search(text)


def kinds_of(question: str) -> list[str]:
    """What it is about: the first part of the lead's question → ['merge', 'publish']. Where exactly — publish_targets."""
    said = words()
    out = ["merge"] if said.merge.search(question) else []
    place = targets.find(question)
    if place.targets or ((said.publish.search(question) or place.unclear) and not said.not_publish.search(question)):
        out.append("publish")
    return out


def publish_targets(ask: dict, text: str, run: dict) -> list[str]:
    """Where "go" opens: the place in the owner's words, else in the recommendation, else in the question. In doubt — []."""
    what, go, said, book = ask.get("what") or "", ask.get("go") or "", words(), targets.current()
    if not said.action.search(f"{what} · {go} · {text}"):
        return []
    if "?" in text:
        return []
    names = targets.names_in(ask, run)
    own, rec, asked = targets.find(text, what), targets.find(go, f"{what} {names}"), targets.find(what, names)
    named = said.publish.search(text)  # the owner names the action: a condition in the recommendation does not matter
    if not (book.readable(text, what) and (named or book.readable(go, what)) and (own.targets or not targets.unread({**ask, "go": "" if named else go}, run))):
        return []  # an unknown word may be a condition
    if own.targets:
        return own.targets
    if rec.unclear or not ((own.unclear and targets.plain(text)) or said.simple.fullmatch(text)):
        return []  # "yes, to the inner one", "yes, tomorrow": the owner added something, and it is not clear what
    if rec.targets:
        found = [t for t in rec.targets if not asked.targets or t in asked.targets]
    elif go and not named and (said.merge.search(go) and not said.action.search(go) or not (
            not said.negation.search(go) and (said.simple.fullmatch(go) or said.yes.match(go) or said.now.match(go) or said.action.match(go)
                                              or (said.merge.match(go) and said.action.search(go))))):
        return []  # the recommendation is about something else: "merge", "option 2", "tomorrow"
    else:
        found = asked.targets
    strict = [t for t in found if targets.current().family(t)]
    if strict and not all(map(targets.plain, (what, go, text))):
        return []  # "prepare a release to production", "release on December 25": an unknown word — ask again
    return strict if own.unclear else found


def approve(run: dict, kinds: list[str], words: str, what: str = "", to: list[str] | None = None) -> None:
    for kind in kinds:
        run.setdefault("approvals", []).append({
            "kind": kind, "words": words, "what": what, **({"targets": to or []} if kind == "publish" else {}),
            "at": dt.datetime.now().astimezone().isoformat(timespec="seconds")})
    if "merge" in kinds and run.pop("rejected", None) and run.get("state") == "rejected":
        run["state"] = "stopped" if run.get("stopped") else "running"  # the owner changed their mind


def approval_targets(approval: dict) -> list[str]:
    """What this consent to publish opens. An old record without targets opens only the place it plainly names."""
    if isinstance(approval.get("targets"), list):
        return approval["targets"]
    words, what = targets.find(approval.get("words") or ""), targets.find(approval.get("what") or "")
    return words.targets or ([] if words.unclear else what.targets)


def reject(run: dict, words: str) -> None:
    """The owner said no: the run is finished; nothing is merged or published without new words of the owner."""
    run.update(state="rejected", rejected={
        "words": words, "at": dt.datetime.now().astimezone().isoformat(timespec="seconds")})
    for kind in KINDS:
        use_approvals(run, kind)


def require_not_rejected(run: dict) -> None:
    if run.get("rejected"):
        raise Refused(f"the owner rejected this work {run['rejected'].get('at', '')[:10]}: \"{run['rejected'].get('words')}\". "
                      "A new try is a new task; if the owner changed their mind — `dispatch approve <run> merge \"<their words>\"`")


def is_conditional(ask: dict) -> bool:
    """"go" to such a question opens nothing: the recommendation has a condition or says "do not …"."""
    go = ask.get("go") or ""
    said = words()
    return bool(said.no_first.match(go) or said.condition.search(go) or said.what_condition.search(ask.get("what") or ""))


def approve_from_answer(run: dict, ask: dict, text: str, kind: str | None = None) -> list[str]:
    """What the answer consents to. A condition in the recommendation or in the answer — nothing; an action the owner names
    ("go, merge") lifts the recommendation's condition, but only for itself. kind — the project's kind from the card."""
    if ask.get("kind") != "decide" or not is_yes(text) or not targets.current().readable(text, ask.get("what") or ""):
        return []
    kinds, named = kinds_of(ask.get("what") or ""), kinds_of(text)
    if is_conditional(ask) or named == ["merge"]:
        kinds = [k for k in kinds if k in named]
    if "merge" in kinds and "merge" not in named and targets.unread(ask, run, "merge"):
        kinds.remove("merge")
    said = {**ask, **{k: targets.of_kind(ask.get(k) or "", kind) for k in ("what", "go")}}
    to = publish_targets(said, targets.of_kind(text, kind), run) if "publish" in kinds else []
    kinds = [k for k in kinds if k != "publish" or to]
    approve(run, kinds, text, ask.get("what") or "", to)
    return kinds


def no_consent(ask: dict, text: str, given: list[str]) -> tuple[list[str], str] | None:
    """The owner said "yes" but there is no consent: (to what, why). A plain refusal or another question — None."""
    said, book, question = words(), targets.current(), ask.get("what") or ""
    asked = kinds_of(question)
    asked += [k for k in kinds_of(text) if k not in asked]  # "go, and to the site" to a question about merging
    missing = [k for k in asked if k not in given]
    if ask.get("kind") != "decide" or not missing:
        return None
    if not said.no_first.match(text or "") and not book.readable(text, question):
        return missing, UNREAD
    if said.soft_yes.match(text or ""):
        return missing, "the answer is not a plain \"yes\""
    if not said.yes.match(text or ""):
        return None
    if not is_yes(text):
        return missing, "the answer has a condition or a question"
    if said.no_first.match(ask.get("go") or "") and not kinds_of(text) and not targets.find(ask["go"]).targets:
        return None  # "go" to "do not merge" agrees not to merge
    if is_conditional(ask) and not given:
        return missing, "the question or the recommendation has a condition"
    if any(targets.unread(ask, {}, k) for k in missing) and kinds_of(text) != ["merge"]:
        return missing, UNREAD
    if "publish" in missing and kinds_of(text) != ["merge"]:
        return missing, UNCLEAR
    return missing, "the answer names another action"


def approvals(run: dict, kind: str) -> list[dict]:
    return [a for a in run.get("approvals") or [] if a.get("kind") == kind]


def use_approvals(run: dict, kind: str) -> None:
    """A consent to merge is for one merge."""
    run["approvals"] = [a for a in run.get("approvals") or [] if a.get("kind") != kind]


def card_path(project: str, home: repos.Home | None = None) -> str:
    """The card, from the root of the repository where the project lives."""
    if home:
        return home.card
    return "PROJECT.md" if project == "hub" else f"projects/{project}/PROJECT.md"


def card_at(sh, root, path: str, rev: str, book_from=None) -> tuple[dict, list[str]] | None:
    """(card, what is wrong) from a commit; None — it has no such file. Git did not answer — Refused.

    book_from — the workshop's copy with descriptions of places, for a card from another repository: the workshop never reads foreign descriptions."""
    try:
        code, out, err = sh.git(root, "ls-tree", "--name-only", "--full-tree", rev, "--", path)
        if code == 0 and not out.strip():
            return None
        if code == 0:
            code, out, err = sh.git(root, "show", f"{rev}:{path}")
    except UnicodeDecodeError:
        return {}, ["the file is not UTF-8"]
    if code != 0:
        raise Refused(f"cannot read the card {path} from {rev}: {err.strip()[:200]}")
    return read_card(out, places_at(book_from, places.MAIN).by_card() if book_from else places_at(root, rev).by_card())


def places_at(root, rev: str) -> places.Book:
    try:
        return places.load(root, rev)
    except places.Damaged as e:
        raise Refused(f"the description of publishing places is damaged: {e}") from e


def narrowed(card: dict, home: repos.Home | None) -> dict:
    """A card from another repository opens only the places the workshop named for it."""
    return {**card, "publish": [c for c in publish_channels(card) if c in home.publish]} if home else card


def run_card(sh, run: dict, hub) -> dict | None:
    """The run's card from origin/main of its repository."""
    try:
        home = repos.of_run(run, hub)
    except repos.Broken as e:
        raise Refused(str(e)) from e
    return card_from_main(sh, repos.folder(run), run.get("project") or "hub", home, hub)


def card_from_main(sh, root, project: str, home: repos.Home | None = None, hub=None) -> dict | None:
    """The card from origin/main: a lead cannot loosen its card with its own branch. A new project is not there — None.

    Unreadable or damaged — Refused: without it nobody knows what the project may do. home — a project in another repository (root is its copy,
    hub the workshop's copy): without a card it is closed."""
    path = card_path(project, home)
    guest = bool(home and home.guest)  # a guest's card lives in the workshop
    found = card_at(sh, hub if guest else root, path, home.tip if home and not guest else places.MAIN, hub if home else None)
    if found is None and home:
        where = "the workshop" if guest else f"the repository {home.repo}"
        raise Refused(f"{where} has no card {path} on origin/{'main' if guest else home.main} — without it the project {project} is closed")
    fix = "repair it in a separate hub task or with a direct push to main"
    if found is None:
        code, out, err = sh.git(root, "ls-tree", "--full-tree", places.MAIN, "--", path.removesuffix("/PROJECT.md"))
        if code != 0:
            raise Refused(f"cannot read origin/main: {err.strip()[:200]}")
        if out.strip():
            raise Refused(f"the project {project} is in main, but it has no card {path} — {fix}")
        return None
    if found[1]:
        raise Refused(f"the card {path} in main is damaged: {'; '.join(found[1])} — {fix}")
    return narrowed(found[0], home)


def require_branch_cards(sh, wt, project: str, in_main: bool, home: repos.Home | None = None, hub=None) -> dict:
    """The cards the branch brings to main are valid and its own is in place. Returns its own."""
    code, out, err = sh.git(wt, "diff", "-z", "--name-only", "--no-renames", "--diff-filter=d", home.tip if home else places.MAIN, "HEAD")
    if code != 0:
        raise Refused(f"cannot read the changes of the branch: {err.strip()[:200]}")
    own, cards = card_path(project, home), r"([^/]+/)?PROJECT\.md" if home else r"(projects/[^/]+/)?PROJECT\.md"
    for path in sorted({own, *(p for p in out.split("\0") if re.fullmatch(cards, p))}):
        found = card_at(sh, wt, path, "HEAD", hub if home else None)
        if found is None and in_main:
            raise Refused(f"the branch deletes the card {path}: without it the project is closed for merging and publishing")
        if found and found[1]:
            raise Refused(f"the card {path} in the branch: {'; '.join(found[1])}")
    return narrowed((card_at(sh, wt, own, "HEAD", hub if home else None) or ({}, []))[0], home)


def require_same_checks(card: dict | None, own: dict, accepted: str | None) -> None:
    """The check command in the branch is the one in main: otherwise a lead could switch it off for itself and everyone after it."""
    if card is None or own.get("checks") == card.get("checks") or accepted:
        return
    raise Refused(f"the branch changes the check command: was `{card.get('checks')}`, now `{own.get('checks')}`. If the task needs it — needs_owner: "
                  "the dispatcher decides itself and merges with --new-checks \"<why>\"")


def require_shown(run: dict) -> None:
    """Verified work merges by itself. Only work the owner said "show me first" about waits."""
    if run.get("show_first") and not approvals(run, "merge"):
        raise Refused(f"the owner asked to see it first: \"{run['show_first']}\" — the lead writes in needs_owner "
                      "\"merge <what> · options · recommendation\"; the dispatcher — `dispatch answer N go` "
                      "or `dispatch merge <run> --approved \"<the owner's words>\"`")


def run_scope(run: dict, card: dict, home: repos.Home | None = None) -> list[str]:
    return split_scope(",".join(run.get("scope_paths") or [])) or default_scope(run["project"], card, home)


def require_scope(sh, run: dict, card: dict, wt, home: repos.Home | None = None, since: str | None = None,
                  outside: str | None = None) -> None:
    """since — what the changes are counted from (usually the main branch). outside — why files
    outside the scope are merged too; the list of places and repositories opens only by name. The branch's files lie in the run's scope, and the scope is no wider than the card in main (wider only by the dispatcher's start --outside)."""
    def within(path: str, area: list[str]) -> bool:
        return in_scope(path, area, always_writable(home))

    scope = run_scope(run, card, home)
    allowed = ["."] if run.get("scope_outside") else default_scope(run["project"], card, home)
    code, out, err = sh.git(wt, "diff", "-z", "--name-only", "--no-renames", since or (home.tip if home else places.MAIN), "HEAD")
    if code != 0:
        raise Refused(f"cannot read the changes of the branch: {err.strip()[:200]}")
    names = [f"{home.mount}/{p}" if home else p for p in out.split("\0") if p]
    alien = [p for p in names if not (within(p, scope) and within(p, allowed) or is_new(p, run.get("new_in")) and "/" in p.removeprefix(run["new_in"]["in"] + "/"))]
    if alien and not outside:
        more = f" and {len(alien) - 5} more" if len(alien) > 5 else ""
        area = ", ".join(scope if allowed == ["."] else dict.fromkeys(p for p in (*scope, *allowed) if within(p, scope) and within(p, allowed)))
        raise Refused(f"the branch has files outside the scope of the run ({area}): {', '.join(alien[:5])}{more}. "
                      "Take them out of the branch; if the task needs them — needs_owner: the dispatcher decides itself, without the owner: `dispatch scope <run> --add <path> \"<why>\"` or a merge with --outside \"<why>\"")
    if run["project"] != "hub" and not home and (own := sorted({*places.listed(wt), repos.FILE} & set(out.split("\0")))) and not all(p in (outside or "") for p in own):
        raise Refused(f"{', '.join(own)} — the description of publishing places and other repositories: a project's lead does not change the gates it publishes through. "
                      "This is a hub task; if it is needed here, the dispatcher merges with --outside \"<why>\" that names each of these files")
