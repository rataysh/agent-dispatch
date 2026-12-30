#!/usr/bin/env python3
"""The dispatcher installed as a plugin: where the tool ends and the person's own begins.

- The tool comes with the plugin; its folder changes with every version.
- The personal folder, HOME (AGENT_DISPATCH_HOME): the list of projects, rules, backlog, cards. Git is not needed there. Its own hub.json may name the
  state (`state`), the agents' copies (`copies`), words of the person's language and publishing places. A chat opened in it or below works with it. The first
  time the person names it: AGENT_DISPATCH_HOME=<folder>; a hub.json that came with someone's repository means nothing (personal.own_state).
- The engine, `<state>/core`: a service git repository made of the two. All the rest of the code sees in it an ordinary workshop:
  cards come from its origin/main, an agent's copy is its worktree — so a running agent keeps its own version through an update.
  Its origin is itself: there is no outside address, the personal cannot be pushed anywhere by mistake. It can be made again.

    engine.py claim [codex]    # UserPromptSubmit of the plugin: this chat becomes the dispatcher; `appoint` — from a Codex chat whose hooks are not approved
    engine.py refresh          # the dispatcher's chat has started: put this version of the tool into the engine
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import address  # noqa: E402
import git_names  # noqa: E402
import personal  # noqa: E402
import switch  # noqa: E402
import workshop  # noqa: E402
from personal import version_of  # noqa: E402

UNFINISHED = "core.unfinished"  # beside the engine while a version is being put into it: the path of that version's engine.py. It stays after a crash, and the next start finishes the work
MARK = "engine.json"  # in the root of the engine and of every copy of it: {"home", "version", "build", "personal"}
STATE = f"~/.local/state/{workshop.BASE}-plugin"
COPIES = f"~/agent-copies/{workshop.BASE}-plugin"
HOME = f"~/{workshop.BASE}"
RULES = "rules.md"
FIRST = {
    "README.md": f"# My {workshop.BASE}\n\nAll yours: `rules.md` — rules for every agent; `repos.json` — the list of projects; `projects/<name>/` — a project's "
                 "card (`PROJECT.md`), rules (`CLAUDE.md`) and backlog (`docs/backlog.md`); `docs/backlog.md` — what is common.\n\n"
                 "If you need more, make it yourself: `stacks/<kind>/` — rules and hooks for all projects whose card says `kind: <kind>`; `hooks/` — hooks named in "
                 "`hub-settings.json`; `skills/<name>/` — skills for agents; `hub.json` — words of your language and publishing places. This is code that agents run: keep only your own.\n\n"
                 "The tool itself is the plugin; your projects stay where they are. Updating, switching off or removing the plugin does not touch this folder.\n",
    "rules.md": "",
    "repos.json": "{}\n",
    "docs/backlog.md": "# Backlog\n\n## Next\n\n## Later\n",
}


class Refused(Exception):
    """A clear reason; printed without a traceback."""


def info(hub: Path | None = None) -> dict | None:
    """The engine's mark; None — this workshop is a repository of its own."""
    try:
        data = json.loads((Path(hub or workshop.HUB) / MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("home") else None


def state_dir() -> Path:
    return Path(os.environ.get("UML_STATE") or STATE).expanduser()


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise Refused(f"git {args[0]} in {root}: {address.hide(done.stderr.strip())[-300:]}")
    return done.stdout


def home_dir(engine: Path) -> Path:
    """The personal folder: named explicitly, the one used before, a new one at the usual place. A folder that is already there is somebody's:
    code from it would run, so it is taken only when the person names it."""
    if named := os.environ.get("AGENT_DISPATCH_HOME") or (info(engine) or {}).get("home"):
        return Path(named).expanduser()
    usual, n = Path(HOME).expanduser(), 1
    free = usual
    while os.path.lexists(free):
        free, n = usual.with_name(f"{usual.name}-personal" + (f"-{n}" if n > 1 else "")), n + 1
    return free


def put(path: Path, data: bytes, mode: int | None = None) -> None:
    """Atomically: a hook may be reading this very file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not (path.is_file() and path.read_bytes() == data):
        tmp = path.with_name(f".{path.name}.{secrets.token_hex(8)}.new")
        try:
            with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o666), "wb") as f:  # never through somebody's link
                f.write(data)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    if mode is not None:
        path.chmod(mode)


def sync(engine: Path, source: Path | None = None, version: str = "") -> bool:
    """Make the engine from the tool (source; None — the one it has) and the personal folder. True — something changed."""
    import dispatch_core as core
    with core.file_lock(engine.parent / "locks" / "engine.lock", wait=60):
        return build(engine, source, version)


def build(engine: Path, source: Path | None, version: str) -> bool:
    fresh = not (engine / ".git").is_dir()
    if fresh:
        engine.mkdir(parents=True, exist_ok=True)
        git(engine, "init", "-q", "-b", "main")
        for key, value in (("user.name", workshop.BASE), ("user.email", f"{workshop.BASE}@localhost"), ("commit.gpgsign", "false"),
                           ("core.hooksPath", "/dev/null"), ("core.excludesFile", "/dev/null"), ("remote.origin.url", str(engine)), ("remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main")):
            git(engine, "config", key, value)
    was, home = info(engine) or {}, home_dir(engine)
    if not was and not os.path.lexists(home):
        workshop.private(home)
    if home.is_dir() and (why := personal.why_not(home)):  # before the engine's history has it
        raise Refused(why)
    for name, text in FIRST.items():
        if not (home / name).exists() and (fresh or not was):
            put(home / name, text.encode())
    if not was and home.is_dir():  # remembered at once: a start that breaks off does not look for another folder next time
        put(engine / MARK, (json.dumps({"home": str(home)}) + "\n").encode())
    if not home.is_dir():
        raise Refused(f"the personal folder {home} is gone: put it back, or name another one in AGENT_DISPATCH_HOME")
    try:  # exact names: by this list files are removed
        have = git_names.listed(engine, "ls-files", "-z", timeout=60)
    except git_names.Unclear as e:
        raise Refused(f"git ls-files in {engine}: {address.hide(str(e))[-300:]}") from e
    if source:
        core = personal.tool(source)
    else:
        core = {rel: engine / rel for rel in have if rel not in (*was.get("personal", []), MARK, workshop.FILE, "CLAUDE.md")}
    mine = {rel: p for rel, p in personal.files(home).items() if rel not in core}
    if source:
        put(engine.parent / UNFINISHED, str(source / "tools/dispatch/engine.py").encode())
    for rel, path in (*core.items(), *mine.items()):
        if path != engine / rel and rel != "CLAUDE.md":
            put(engine / rel, path.read_bytes(), 0o755 if os.access(path, os.X_OK) else 0o644)
    rules = home / RULES
    base = (source / "CLAUDE.md").read_text(encoding="utf-8") if source else was.get("rules", "")
    own = rules.read_text(encoding="utf-8").strip() if rules.is_file() else ""
    put(engine / "CLAUDE.md", (base.rstrip() + (f"\n\n## Rules of the person\n\n{own}" if own else "") + "\n").encode())
    own = personal.settings(home)
    copies = Path(os.environ.get("UML_WORKTREES") or own.get("copies") or COPIES).expanduser()
    hub = {"name": switch.PLUGIN, **own, "state": str(engine.parent), "copies": str(copies)}
    put(engine / workshop.FILE, (json.dumps(hub, ensure_ascii=False, indent=2) + "\n").encode())
    mark = {"home": str(home), "version": version or was.get("version", ""), "build": personal.build_of(source) if source else was.get("build", ""), "personal": sorted(mine), "rules": base}
    put(engine / MARK, (json.dumps(mark, ensure_ascii=False, indent=2) + "\n").encode())
    for rel in set(have) - {*core, *mine, MARK, workshop.FILE, "CLAUDE.md"}:
        (engine / rel).unlink(missing_ok=True)
    git(engine, "add", "-A")
    changed = bool(git(engine, "status", "--porcelain").strip())
    if changed:
        git(engine, "commit", "-q", "-m", f"{workshop.BASE} {mark['version']}")
    if changed or fresh:
        git(engine, "fetch", "-q", "origin")
    if source:
        (engine.parent / UNFINISHED).unlink(missing_ok=True)
        ready_made(engine, source)
    return changed


def ready_made(engine: Path, source: Path) -> None:
    """A built terminal holder for this machine, if the plugin brings one; otherwise the first start builds it."""
    import terminals
    machine = os.uname()
    built = source / "prebuilt" / f"{machine.sysname}-{machine.machine}".lower() / "agent-term"
    if not built.is_file() or terminals.any_own(engine.parent / "terms"):
        return
    target = engine / terminals.BUILT
    stamp = engine / terminals.TOOL / terminals.STAMP
    made_of = terminals.source(engine / terminals.TOOL)
    if target.exists() and stamp.is_file() and stamp.read_text() == made_of:
        return
    put(target, built.read_bytes(), 0o755)
    stamp.write_text(made_of)


def before(command: str) -> None:
    """Called by `dispatch`: the person's texts may have changed since the last command."""
    engine = workshop.main_copy()
    if info(engine) and command in ("start", "merge", "backlog", "connect", "recover", "answer", "approve"):
        sync(engine)


# ---------------------------------------------------------------- the plugin's hooks


def is_own_command(prompt: str) -> bool:
    return bool(re.match(rf"\[?[/$]{switch.PLUGIN}:dispatch\b", str(prompt or "").strip()))


def is_claim(prompt: str, elsewhere: bool, home: Path | None = None) -> bool:
    """The whole prompt is an appointment, or it is our own command. Narrower than in a workshop: this hook hears every chat.
    In the person's own folder (home) — as in a workshop, in the words of their language too."""
    import dispatch_core as core
    import speech
    text = str(prompt or "").strip()
    if is_own_command(text) or home and core.is_claim(text, home):
        return True
    return not elsewhere and bool(re.match(r"\[?[/$]dispatch(?![\w-])", text) or re.fullmatch(rf"{speech.local().any('claim')}[\s.!]*", text, re.I))


def other_workshop(cwd: str) -> bool:
    """The chat stands in a workshop with a dispatcher of its own."""
    here = Path(cwd or "/")
    return any((p / ".claude/hooks/dispatcher-claim.py").is_file() for p in (here, *here.parents))


def guide(source: Path) -> str:
    """The skill is loaded by the plugin's own command only; words of the person do not load it."""
    path = source.parent / "skills/dispatch/SKILL.md"
    return f"How to work: {path} — unless its text is already in this chat, read it whole before anything else and follow it.\n" if path.is_file() else ""


def words(engine: Path, program: str, source: Path) -> str:
    import page_mode
    import plain
    import repos
    try:
        known = ", ".join(sorted({*repos.table(engine), *plain.table(engine)})) or "none yet: `dispatch connect <folder>`"
    except repos.Broken as e:
        known = f"cannot be read: {e}"
    data = info(engine) or {}
    return (f"This chat is the dispatcher of {workshop.BASE} {data.get('version')}. The previous one, if any, is released.\n"
            f"{guide(source)}"
            f"The command `dispatch` (also written tools/dispatch/dispatch) is {engine}/tools/dispatch/dispatch — call it by this full path.\n"
            f"The person's folder: {data.get('home')} (rules.md, repos.json, projects/<name>/PROJECT.md, docs/backlog.md); you may edit it. Projects: {known}.\n"
            + page_mode.greeting(engine.parent)
            + ("Start agents with `--agent codex` unless the person asks for another program.\n" if program == "codex" else ""))


def claim(data: dict, program: str) -> str | None:
    if os.environ.get("UML_ROLE") or not data.get("session_id"):
        return None
    home, state = personal.settle(data.get("cwd")), state_dir()
    if switched := switch.by_prompt(data.get("prompt"), state):
        return switched
    if not is_claim(data.get("prompt"), other_workshop(data.get("cwd")), home):
        return None
    if switch.off(state):
        if not is_own_command(data.get("prompt")):
            return None
        return switch.HOW + f" (the full path: {state}/core/tools/dispatch/dispatch). This chat is not the dispatcher until then."
    return personal.not_here(state) or appoint(state, str(data["session_id"]), data.get("cwd"), program)


def appoint(state: Path, session: str, cwd: str | None, program: str) -> str:
    import codex_wake
    import dispatch_core as core
    engine, source = state / "core", workshop.HUB
    core.Paths(state=state, hub=engine).ensure()
    first = not info(engine)
    sync(engine, source, version_of(source))
    core.write_dispatcher(core.Paths(state=state, hub=engine), session, cwd, program)
    codex_wake.keep_both(state)
    return words(engine, program, source) + (skipped(engine) if first else "")


def skipped(engine: Path) -> str:
    usual, home = Path(HOME).expanduser(), Path((info(engine) or {}).get("home") or "/")
    if home == usual or not home.name.startswith(usual.name + "-personal"):
        return ""
    return (f"Tell the person: {usual} was already there and is not touched, their folder is {home}. If the old one is theirs, from an earlier installation: "
            f"a new chat started once as `AGENT_DISPATCH_HOME={usual} claude` (or codex) and appointed the dispatcher takes it.\n")


def main(argv: list[str]) -> int:
    if argv[:1] == ["appoint"]:  # Codex, when the person has not approved the hooks: their command asked for it in this chat
        personal.settle(os.getcwd())
        if os.environ.get("UML_ROLE") or os.environ.get("CLAUDE_CODE_SESSION_ID") or switch.off(state_dir()):
            print(switch.HOW if switch.off(state_dir()) else "engine: only the person appoints the dispatcher, with the plugin's command", file=sys.stderr)
            return 1
        print(personal.not_here(state_dir()) or appoint(state_dir(), os.environ.get("CODEX_SESSION_ID") or os.environ.get("CODEX_THREAD_ID") or f"codex-{secrets.token_hex(8)}", os.getcwd(), "codex"))
        return 0
    try:
        data = json.load(sys.stdin) if not sys.stdin.isatty() else {}
    except ValueError:
        data = {}
    try:
        if argv[:1] == ["refresh"]:
            import renew
            personal.settle(data.get("cwd"))
            renew.refresh(state_dir() / "core", workshop.HUB, codex="codex" in argv)
            return 0
        text = claim(data, argv[1] if len(argv) > 1 else "claude") if argv[:1] == ["claim"] else None
    except Exception as e:  # noqa: BLE001 — a hook never gets in the way of the person's prompt, but says what is wrong
        text = address.hide(f"{workshop.BASE} could not start: {e}. Tell the person; do not work around it.")
    if text:  # after refresh hook.sh goes on with plain text of recall.py: JSON before it could not be read
        print(text if argv[:1] == ["refresh"] else json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
