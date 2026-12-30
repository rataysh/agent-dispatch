#!/usr/bin/env python3
"""The plugin agent-dispatch from this repository: `build.py [--check]` or `build.py <folder> [--with retro] [--with binary]`.

The result is a catalogue of plugins: `.claude-plugin/marketplace.json` and `plugins/agent-dispatch/`. Without a folder it is made in this repository
and committed: people install the plugin straight from the git server. The code is not forked: `core/` is the same files git has here (without tests, the
demo project and the installer), README is the one of the repository, the rest is from `parts/`. retro and a built agent-term are added only on request
and only in another folder: the plugin catalogues have doubts about the review of chats and hold back binary files.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools/dispatch"))
import git_names  # noqa: E402

PARTS = Path(__file__).resolve().parent / "parts"
SUFFIX = ".in"
NAME = "agent-dispatch"
EXTRA = ("retro", "binary")
CORE = (".agents/", ".claude/hooks/", "stacks/", "tools/agent-hooks/", "tools/agent-term/", "tools/dispatch/", "tools/fetch/", "tools/replace/", "tools/repo-hygiene/", "tools/stack/",
        "tools/worktree/", "tools/worktree-gc/", "work/_template/")
FILES = (".gitignore", "LICENSE", "THIRD_PARTY.md")
SKIP = re.compile(r"(^|/)(test_[^/]*\.py|testdata/.*|testkit\.py|hook_testkit\.py)$|^stacks/README\.md$|^tools/dispatch/chat-settings\.json$")
LINK = re.compile(r"(!?)\[([^\]]*)\]\(([^)\s#]+)(#[^)\s]*)?\)")
WATCH = 604800  # seconds; the same as the watcher in chat-settings.json


class Refused(Exception):
    """The build cannot go on: the reason is for a person."""


def hook(event: str, codex: bool = False) -> str:
    """The plugin's root of an open chat may be gone after an update: then the hook is silent instead of breaking the chat."""
    return f'[ ! -f "${{CLAUDE_PLUGIN_ROOT}}/hooks/hook.sh" ] || sh "${{CLAUDE_PLUGIN_ROOT}}/hooks/hook.sh" {event}' + (" codex" if codex else "")


def entry(command: str, timeout: int, matcher: str = "", **more) -> dict:
    return {**({"matcher": matcher} if matcher else {}), "hooks": [{"type": "command", "command": command, "timeout": timeout, **more}]}


def hooks(codex: bool) -> dict:
    """The hooks of a workshop's chat (chat-settings.json), but through hook.sh: it lets every chat pass except the dispatcher.

    Codex does not know asyncRewake: a watcher in Stop would hold the turn, so it is not there."""
    chat = json.loads((REPO / "tools/dispatch/chat-settings.json").read_text(encoding="utf-8"))["hooks"]
    guards: dict[str, list[tuple[str, int]]] = {}
    for row in chat["PreToolUse"]:
        found = [(re.search(r"/([\w-]+)\.py", h["command"])[1], h["timeout"]) for h in row["hooks"]]
        guards.setdefault(row["matcher"], []).extend(found)
    if codex:
        guards = {"Bash": guards["Bash|Monitor"]}  # Codex has no Monitor
    out = {"SessionStart": [entry(hook("start", codex), 60, "startup|compact|resume")], "UserPromptSubmit": [entry(hook("prompt", codex), 60)],
           "PreToolUse": [entry(hook("guards " + " ".join(n for n, _ in names)), sum(t for _, t in names), m) for m, names in guards.items()]}
    if not codex:
        out["Stop"] = [entry(hook(f"watch {WATCH}"), WATCH, asyncRewake=True)]
    return {"hooks": out} if codex else {"modules": ["./idle.ts"], "hooks": out}


def skill(text: str, title: str, description: str, preface: str) -> str:
    """The workshop's skill under another header: only a person calls it, so ordinary chats do not carry its description."""
    body = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S).lstrip()
    head, _, rest = body.partition("\n")
    return f"---\nname: {title}\ndescription: {json.dumps(description)}\ndisable-model-invocation: true\n---\n\n{head}\n\n{preface.strip()}\n{rest}"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def known() -> list[str]:
    """Files git has here: something lying around does not get into the plugin."""
    return [rel for rel in listed() if (REPO / rel).is_file()]


def listed(*args: str) -> list[str]:
    try:
        return git_names.listed(REPO, "ls-files", "-z", *args)
    except git_names.Unclear as e:
        raise Refused(f"git did not list the files: {e}") from e


def goes_in(rel: str, core: tuple[str, ...] = CORE) -> bool:
    return (rel.startswith(core) or rel in FILES or rel == "README.md") and not SKIP.search(rel)


def require_all_in_git(core: tuple[str, ...]) -> None:
    """A new file git does not know yet would be left out in silence, and a new part would get in past git. What .gitignore names is not counted; a personal list of exceptions is no excuse."""
    around = [rel for rel in listed("--others", "--exclude-per-directory=.gitignore") if goes_in(rel, core) or rel.startswith(("tools/plugin/", ".claude/skills/")) and not SKIP.search(rel)]
    if around:
        raise Refused(f"git does not have {', '.join(map(git_names.shown, around[:5]))}{f' and {len(around) - 5} more' if len(around) > 5 else ''}: `git add` what belongs here, move the rest away, and repeat")


def clear(dest: Path) -> None:
    """Only an earlier build is replaced."""
    names = sorted(p.name for p in dest.iterdir() if p.name != ".DS_Store") if dest.exists() else []
    if dest != REPO and names and (names != [".claude-plugin", "plugins"] or [p.name for p in (dest / "plugins").iterdir()] != [NAME]):
        raise Refused(f"{dest} is not empty, and it is not an earlier build of the plugin")
    shutil.rmtree(dest / "plugins" / NAME, ignore_errors=True)
    (dest / ".claude-plugin/marketplace.json").unlink(missing_ok=True)


def place(rel: str) -> str:
    """Where a file of the repository is in the plugin."""
    return rel if rel in ("README.md", *FILES[1:]) else f"core/{rel}"


def links(plugin: Path) -> None:
    """Links of the documents as they are in the plugin: to a file that is not in it — only the words."""
    back = {place(rel): rel for rel in known()}
    for path in plugin.rglob("*.md"):
        here = path.relative_to(plugin).as_posix()
        if here not in back:
            continue

        def there(m: re.Match) -> str:
            if re.match(r"[a-z]+:", m[3]):
                return m[0]
            rel = posixpath.normpath(posixpath.join(posixpath.dirname(back[here]), m[3])).removeprefix(f"plugins/{NAME}/")
            found = next((p for p in (place(rel), rel) if (plugin / p).exists()), None)
            if found is None:
                return "" if m[1] else m[2]
            return f"{m[1]}[{m[2]}]({posixpath.relpath(found, posixpath.dirname(here) or '.')}{m[4] or ''})"
        path.write_text(LINK.sub(there, path.read_text(encoding="utf-8")), encoding="utf-8")


def build(dest: Path, extra: tuple[str, ...] = ()) -> Path:
    """The plugin's folder inside the catalogue dest."""
    core = (*CORE, *(("tools/retro/",) if "retro" in extra else ()))
    require_all_in_git(core)
    clear(dest)
    manifest = json.loads((PARTS / "plugin.json.in").read_text(encoding="utf-8"))
    plugin = dest / "plugins" / NAME
    for rel in known():
        if goes_in(rel, core):
            target = plugin / place(rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / rel, target)
    for path in sorted(PARTS.rglob(f"*{SUFFIX}")):
        rel = path.relative_to(PARTS).as_posix().removesuffix(SUFFIX)
        if rel not in ("plugin.json", "openai.yaml", "skills/preface.md"):
            write(plugin / rel, path.read_text(encoding="utf-8"))
    write(plugin / "skills/dispatch/SKILL.md", skill(read(".claude/skills/dispatch/SKILL.md"), "dispatch", "Appoint this chat the dispatcher: it takes tasks, starts an agent for each in its own "
                                                     "terminal, brings their questions as a numbered list and merges the results.", (PARTS / "skills/preface.md.in").read_text(encoding="utf-8")))
    if "retro" in extra:
        write(plugin / "skills/retro/SKILL.md", skill(read(".claude/skills/retro/SKILL.md"), "retro", "Review of the agents' chats over a period: one private page with proposals.",
                                                      "Paths `tools/…` below are in the folder `core` of agent-dispatch's state: `~/.local/state/agent-dispatch-plugin/core` unless your `hub.json` names another state."))
    for folder in (plugin / "skills").iterdir():
        write(folder / "agents/openai.yaml", (PARTS / "openai.yaml.in").read_text(encoding="utf-8"))
    write(plugin / "hooks/hooks.json", dump(hooks(codex=False)))
    write(plugin / "hooks/codex.json", dump(hooks(codex=True)))
    write(plugin / ".claude-plugin/plugin.json", dump(manifest))
    write(plugin / ".codex-plugin/plugin.json", dump({**manifest, "hooks": "./hooks/codex.json", "skills": "./skills/"}))
    write(dest / ".claude-plugin/marketplace.json", dump({
        "name": NAME, "owner": manifest["author"], "description": manifest["description"],
        "plugins": [{"name": NAME, "source": f"./plugins/{NAME}", "description": manifest["description"]}]}))
    shutil.copy(REPO / "tools/plugin/icon.png", plugin / ".claude-plugin/icon.png")
    links(plugin)
    if "binary" in extra:
        binary(plugin)
    return plugin


def tree(root: Path) -> dict[str, tuple]:
    files = [root / ".claude-plugin/marketplace.json", *(root / "plugins" / NAME).rglob("*")]
    return {p.relative_to(root).as_posix(): (p.read_bytes(), os.access(p, os.X_OK)) for p in files if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts}


def differ(one: dict, other: dict) -> list[str]:
    return sorted(rel for rel in {*one, *other} if one.get(rel) != other.get(rel))


def require_new_version(dest: Path, extra: tuple[str, ...]) -> None:
    """dest may be somebody's catalogue already, and `plugin update` looks at the number only: another build under the same number reaches nobody."""
    old = dest / "plugins" / NAME / ".claude-plugin/plugin.json"
    if not old.is_file():
        return
    version = json.loads((PARTS / "plugin.json.in").read_text(encoding="utf-8"))["version"]
    if json.loads(old.read_text(encoding="utf-8")).get("version") != version:
        return
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp), extra)
        if changed := differ(tree(dest), tree(Path(tmp))):
            raise Refused(f"{dest} already has another build of {version}, an update would not bring the changes: raise `version` in tools/plugin/parts/plugin.json.in "
                          f"and write it in CHANGELOG.md. Changed: {', '.join(changed[:10])}. The earlier build is not touched")


def behind(repo: Path) -> str:
    """A plugin installed from dist/ gets what is there, not what is built in the repository. dist/ is not rebuilt by itself: the hooks of an open chat run right from it."""
    try:
        there = json.loads((repo / "dist/plugins" / NAME / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return ""
    ours = json.loads((PARTS / "plugin.json.in").read_text(encoding="utf-8"))["version"]
    return "" if there == ours else f"dist/ still has {there}, an update from it will not bring {ours}. When this version is checked: python3 tools/plugin/build.py dist"


def stale() -> list[str]:
    """Files of the committed plugin that differ from what the sources give now."""
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp))
        return differ(tree(REPO), tree(Path(tmp)))


def binary(plugin: Path) -> None:
    """A built agent-term, only for the machine it is built on. A separate build: the ordinary one holds paths of the builder's home folder."""
    import terminals
    program = terminals.cargo()
    if not program:
        raise Refused(terminals.no_rust())
    machine = os.uname()
    target = plugin / "core/prebuilt" / f"{machine.sysname}-{machine.machine}".lower() / "agent-term"
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "CARGO_TARGET_DIR": tmp, "RUSTFLAGS": f"--remap-path-prefix={Path.home()}=/build --remap-path-prefix={REPO}=/build"}
        done = subprocess.run([program, "build", "--release", "--locked", "--quiet"], cwd=REPO / terminals.TOOL, env=env, capture_output=True, text=True, timeout=terminals.BUILD_SEC)
        if done.returncode != 0:
            raise Refused(terminals.why_not(done.stderr))
        target.parent.mkdir(parents=True)
        shutil.copy(Path(tmp) / "release/agent-term", target)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, nargs="?", default=REPO)
    parser.add_argument("--check", action="store_true", help="is the plugin in this repository the same as its sources")
    parser.add_argument("--with", dest="extra", action="append", default=[], choices=EXTRA)
    args = parser.parse_args(argv)
    dest = args.folder.expanduser().resolve()
    try:
        if args.check:
            if old := stale():
                raise Refused("the plugin in the repository is older than its sources, run tools/plugin/build.py: " + ", ".join(old[:10]))
            return 0
        if args.extra and dest == REPO:
            raise Refused("--with needs a folder: the plugin in this repository is the ordinary one")
        if dest != REPO:  # here it is rebuilt all the time while the work goes on
            require_new_version(dest, tuple(args.extra))
        print(f"plugin: {build(dest, tuple(args.extra))}")
        if dest == REPO and (old := behind(REPO)):
            print(old)
    except Refused as e:
        print(f"build: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
