#!/usr/bin/env python3
"""The plugin agent-dispatch from this repository: `build.py [<folder>] [--with retro] [--with binary]`, `dist/` by default.

The result is a catalogue of plugins: `.claude-plugin/marketplace.json` and `plugins/agent-dispatch/`. The code is not forked: `core/` is the same
files git has here (without tests, the demo project and the installer), the rest is from `parts/`. retro and a built agent-term are added only on request:
the plugin catalogues have doubts about the review of chats and hold back binary files.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[2]
PARTS = Path(__file__).resolve().parent / "parts"
SUFFIX = ".in"
NAME = "agent-dispatch"
EXTRA = ("retro", "binary")
CORE = (".claude/hooks/", "stacks/", "tools/agent-hooks/", "tools/agent-term/", "tools/dispatch/", "tools/repo-hygiene/", "tools/stack/",
        "tools/worktree/", "tools/worktree-gc/", "work/_template/")
FILES = (".gitignore", "LICENSE", "THIRD_PARTY.md")
SKIP = re.compile(r"(^|/)(test_[^/]*\.py|testdata/.*|testkit\.py|hook_testkit\.py)$|^stacks/README\.md$|^tools/dispatch/chat-settings\.json$")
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
        guards = {"Bash": guards["Bash"]}
    out = {"SessionStart": [entry(hook("start"), 60, "startup|compact|resume")], "UserPromptSubmit": [entry(hook("prompt", codex), 60)],
           "PreToolUse": [entry(hook("guards " + " ".join(n for n, _ in names)), sum(t for _, t in names), m) for m, names in guards.items()]}
    if not codex:
        out["Stop"] = [entry(hook(f"watch {WATCH}"), WATCH, asyncRewake=True)]
    return {"hooks": out}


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
    out = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z"], check=True, capture_output=True, text=True).stdout
    return [rel for rel in out.split("\0") if rel and (REPO / rel).is_file()]


def clear(dest: Path) -> None:
    """Only an earlier build is replaced."""
    if not dest.exists() or not any(dest.iterdir()):
        return
    if sorted(p.name for p in dest.iterdir() if p.name != ".DS_Store") != [".claude-plugin", "plugins"] or [p.name for p in (dest / "plugins").iterdir()] != [NAME]:
        raise Refused(f"{dest} is not empty, and it is not an earlier build of the plugin")
    for old in (".claude-plugin", "plugins"):
        shutil.rmtree(dest / old)


def build(dest: Path, extra: tuple[str, ...] = ()) -> Path:
    """The plugin's folder inside the catalogue dest."""
    clear(dest)
    manifest = json.loads((PARTS / "plugin.json.in").read_text(encoding="utf-8"))
    plugin = dest / "plugins" / NAME
    core = (*CORE, *(("tools/retro/",) if "retro" in extra else ()))
    for rel in known():
        if (rel.startswith(core) or rel in FILES) and not SKIP.search(rel):
            target = plugin / rel if rel in FILES[1:] else plugin / "core" / rel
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
    if "binary" in extra:
        binary(plugin)
    return plugin


def binary(plugin: Path) -> None:
    """A built agent-term, only for the machine it is built on. A separate build: the ordinary one holds paths of the builder's home folder."""
    sys.path.insert(0, str(REPO / "tools/dispatch"))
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
    parser.add_argument("folder", type=Path, nargs="?", default=REPO / "dist")
    parser.add_argument("--with", dest="extra", action="append", default=[], choices=EXTRA)
    args = parser.parse_args(argv)
    try:
        print(f"plugin: {build(args.folder.expanduser().resolve(), tuple(args.extra))}")
    except Refused as e:
        print(f"build: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
