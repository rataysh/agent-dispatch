#!/usr/bin/env python3
"""PreToolUse(Bash) hook — nothing goes public unless the project card or the owner's "go" allows it.

Which places exist and which commands lead there is described by the projects (``publish.json``, listed in ``hub.json``;
format — tools/dispatch/README.md). This hook only knows how to recognise a command and who may run it:
- a command of a place — closed until the place is in ``publish`` of PROJECT.md on origin/main and its description lets a card
  open it, or the run has a ``publish`` approval for exactly this place (``dispatch answer N go``, ``dispatch approve``;
  old records without ``targets`` open only the place they name). A damaged card closes everything;
- ``never`` of a description — a tool nobody calls by hand, or a request, code or table that goes past the project's own
  command: closed in any chat (the tool — for roles). A request inside a script file is not seen here;
- a known deploy tool (DEPLOYERS) that no project described, and a command of npm, pnpm, yarn, bun or npx with publish, deploy or release in it,
  a script's name included, unless it is on the short list of safe ones — closed for roles. When it is not clear what runs — closed too.
  A word given to an ordinary command (jest -c vercel) is not a tool. Any other way out (cargo publish, docker push, make deploy, a script with another name) is not recognised: this is a guard against a mistake
Descriptions are read from origin/main: a branch cannot weaken them. A damaged one, or no origin/main, closes every command of a
role except reading, git and unittest, so that it can be repaired; ``never`` of the undamaged ones still holds in any chat.
The dispatcher chat: only from the copy of the run that has the approval (within 24 h) — a "go" for one project does not
open another. Roles only (UML_ROLE, dispatcher.json); ordinary chats pass. An error before the command is recognised as
publishing passes, after it — denies.
"""
import datetime as dt
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402  puts tools/dispatch on the path
import places  # noqa: E402
from package_commands import MANAGERS, NOT_KNOWN, RUNNERS  # noqa: E402
from publish_commands import READERS, channel, goes_past  # noqa: E402

REPAIR = (READERS | {"cd", "pushd", "echo", "printf", "true", "false", "pwd", "dispatch", "sort", "uniq", "cut", "tr", "jq", "test", "[", "[[",
                     "for", "do", "done", "fi", "exit", "sleep", "date", "which", "basename", "dirname", "mkdir", "export"}) - {"chmod"}  # works while damaged
MODULES = ("unittest", "json.tool")


def tool_reason(tool: str, book) -> str:
    if tool.startswith(NOT_KNOWN):
        return (f"cannot tell what `{tool[1:]}` runs, and it has a word of publishing in it: an option this guard does not know stands before the command, and the next "
                "word may be its value. Write options as --name=value or after the command")
    if tool.split()[0] in (*MANAGERS, *RUNNERS, "node"):
        return (f"`{tool}` looks like publishing (publish, deploy or release in the command or in the script's name), and no project describes this publishing place "
                "(publish.json, \"Publishing places\" in tools/dispatch/README.md). Pass: reading, install, test, lint, build, `npm publish --dry-run`. If it only prepares "
                "files, run what the script does directly; if it does publish, it is the person's own step: write needs_owner with the command")
    whys = [r["why"] for r in book.never if r.get("tool") == tool]
    return f"do not call {tool} by hand: " + ("; ".join(whys) or "no project describes this publishing place (publish.json, "
                                                "\"Publishing places\" in tools/dispatch/README.md). Until then it is the person's own step: write needs_owner with the command")


def fits(approval: dict, way: str) -> bool:
    import policy
    return way in policy.approval_targets(approval)


def ask_for(way: str, approvals: list[dict]) -> str:
    import policy
    import targets
    book = targets.current()
    given = sorted({t for a in approvals for t in policy.approval_targets(a)})
    only = f" There is consent only for: {', '.join(given)}." if given else ""
    return (f"publishing \"{way}\" ({book.title(way)}) waits for the owner's \"go\".{only} Write in the status: "
            f"needs_owner: publish <what> <{' | '.join(book.phrases())}> · options · recommendation")


def recent(approval: dict) -> bool:
    try:
        at = dt.datetime.fromisoformat(approval["at"])
        return dt.datetime.now().astimezone() - at < dt.timedelta(hours=24)
    except (KeyError, ValueError, TypeError):
        return False


def agent_problem(way: str, env, cwd: Path) -> str | None:
    import dispatch_core as core
    import targets

    sh, hub = core.Shell(), Path(env.get("UML_HUB") or hooklib.HUB)
    project, run_id = env.get("UML_PROJECT") or "", env.get("UML_RUN") or ""
    run = hooklib.read_json(hooklib.state_dir(env) / "runs" / f"{run_id}.json", {}) or {}
    project = project or run.get("project") or "hub"
    if env.get("UML_REPO") and not run.get("repo"):
        return f"publishing is closed: cannot read the record of run {run_id}, and the project lives in another repository"
    card = core.policy.run_card(sh, run, hub) if run.get("repo") else own_card(core, sh, hub, project)
    given = core.policy.approvals(run, "publish")
    if any(fits(a, way) for a in given) or (way in targets.current().by_card() and way in core.publish_channels(card)):
        return None
    return ask_for(way, given)


def own_card(core, sh, hub: Path, project: str) -> dict:
    """The card on origin/main; a new project is judged by its branch. Refused when the card is damaged."""
    card = core.policy.card_from_main(sh, hub, project)
    if card is not None:
        return card
    path = core.card_file(hub, project)
    card, wrong = core.read_card(path.read_text(encoding="utf-8"), core.targets.current().by_card()) if path.is_file() else ({}, [])
    if wrong:
        raise core.policy.Refused(f"the card {project}/PROJECT.md is damaged: {'; '.join(wrong)}")
    return card


def own_copy(run: dict, cwd: Path) -> bool:
    """The command runs in this run's copy; the shared main copy belongs to a run only while it is going on."""
    if not run.get("worktree") or (run.get("main_copy") and run.get("state") not in ("starting", "running")):
        return False
    return Path(os.path.realpath(cwd)).is_relative_to(os.path.realpath(run["worktree"]))


def dispatcher_problem(way: str, env, cwd: Path) -> str | None:
    import dispatch_core as core

    for path in (hooklib.state_dir(env) / "runs").glob("*.json"):
        run = hooklib.read_json(path, {}) or {}
        if own_copy(run, cwd) and any(recent(a) and fits(a, way) for a in core.policy.approvals(run, "publish")):
            if run.get("repo"):
                core.policy.run_card(core.Shell(), run, Path(run["worktree"]))
            else:
                own_card(core, core.Shell(), Path(run["worktree"]), run.get("project") or "hub")
            return None
    return (f"publishing \"{way}\" is the lead's work after the owner's \"go\": `dispatch answer N go` or "
            f"`dispatch approve <run> publish \"<the owner's words>\" --to {way}`, then the lead publishes")


def closed_while_damaged(argv: list[str]) -> bool:
    """No description — no way to tell publishing from work: only reading, git and tests pass."""
    name = os.path.basename(argv[0])
    if name == "find":
        return any(a.startswith(("-exec", "-ok")) or a == "-delete" for a in argv)
    if name.startswith("python"):
        i = 1
        while i < len(argv) and argv[i].startswith("-") and argv[i] != "-m":
            i += 2 if argv[i] in ("-X", "-W") else 1
        return argv[i:i + 1] != ["-m"] or argv[i + 1:i + 2] not in [[m] for m in MODULES]
    return name not in REPAIR


def closed_for(data: dict) -> bool:
    """Is it a role? With hub.json itself damaged nobody knows who the dispatcher is — then closed for every chat."""
    try:
        return bool(hooklib.role(data))
    except ValueError:
        return True


def decide(data: dict) -> str | None:
    data = hooklib.with_values(data)
    found = hooklib.bash_commands(data)
    if not found:
        return None
    import targets
    hub, closed = os.environ.get("UML_HUB") or hooklib.HUB, closed_for(data)

    def past(rules) -> str | None:
        return next((r["why"] for r in rules if any(goes_past(r, argv, data["tool_input"]["command"]) for argv, _ in found)), None)

    try:
        targets.use(places.load(hub, strict=closed))
    except Exception as e:  # noqa: BLE001  damaged description, git did not answer
        if closed and any(closed_while_damaged(argv) for argv, _ in found):
            return f"publishing is closed, cannot read the places, and other commands are closed too until the repair: {e}. Reading, editing files, git and python3 -m unittest work"
        print(f"[publish-guard] cannot read the publishing places: {e}", file=sys.stderr)
        return past(places.never_left(hub))
    book = targets.current()
    if why := past(book.never):
        return why
    ways = [(w, cwd) for argv, cwd in found if (w := channel(argv, cwd, book))]
    if not ways:
        return None
    try:
        who = hooklib.role(data)
        if not who:
            return None
        if who == "research":
            return "a researcher must not publish: put the proposal in the report"
        if tool := next((w[1:] for w, _ in ways if w.startswith("!")), None):
            return tool_reason(tool, book)
        check = dispatcher_problem if who == "dispatcher" else agent_problem
        return next((why for w, cwd in ways if (why := check(w, os.environ, cwd))), None)
    except Exception as e:  # noqa: BLE001  publishing cannot be undone: unknown is "no", also for a damaged card
        return f"publishing is closed: {e if type(e).__name__ == 'Refused' else f'the check failed ({type(e).__name__}: {e})'}"


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("publish-guard", decide))
