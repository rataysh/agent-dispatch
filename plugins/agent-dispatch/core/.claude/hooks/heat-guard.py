#!/usr/bin/env python3
"""PreToolUse(Bash|Monitor) hook — an agent starts heavy work only through tools/dispatch/machine.py: one at a time on this computer, and not on a warm one.

Heavy is what `heavy_programs` of machine.json names: Blender, Unity without a window, neural upscalers; called by itself, from a shell script, or from a program
whose text names it in quotes; and the person's own scripts from `heavy_scripts` (a browser with a 3D game, bots that play). Whether it may start now is not
this hook's question: machine.py answers and waits. Passes: a command behind `machine.py run --`, a line after `machine.py take`, a script that calls machine.py itself.
Not seen: a program that starts the heavy one through a module of its own. What already runs is not touched.
"""
import fnmatch
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402
import machine_rules  # noqa: E402  hooklib has added tools/dispatch
import wrappers  # noqa: E402

LARGEST = 200_000
STARTS = re.compile(r"subprocess|child_process|os\.(?:system|exec|spawn|posix_spawn)|Popen|create_subprocess|execa|\$`")  # a script that only talks about Blender starts nothing
MADE_UP = re.compile(r"\bUML_(?:HEAT_LEVEL|LOAD_PER_CORE|DISK_FREE_GB)=")  # for tests with a state folder of their own
TAKEN = re.compile(r"machine\.py[\"']?\s+take\b(?:\"[^\"]*\"|'[^']*'|[^;&|\n\"'])*(?:&&|\|\|\s*exit\b)")  # its refusal, code 75, stops what follows
ABOUT = ("--version", "-v", "-version", "--help", "-h")


def heavy(argv: list[str], rules: dict) -> str:
    own = argv[1:argv.index("--")] if "--" in argv else argv[1:]
    name = os.path.basename(re.sub(r"^\$\{\w+:?-(.+)\}$", r"\1", argv[0]))  # ${BLENDER:-blender}
    if name == "open" and "-a" in own and "--args" in own:
        name = os.path.basename("".join(own[own.index("-a") + 1:][:1])).removesuffix(".app")
    if name.lower() not in [x.lower() for x in rules["heavy_programs"]] or set(ABOUT) & set(own) or name.lower() == "unity" and "-batchmode" not in argv:
        return ""
    return name


def is_folder(text: str, found: re.Match, near: list[Path]) -> bool:
    """A folder that only has the name of a program: the path goes on after it, or there is such a folder."""
    before, after = text[:found.start()], text[found.end():]
    if re.match(r"\s*/", after) or re.search(r"join\([^()]*$", before) and re.match(r"\s*,", after):
        return True
    word = re.search(r"""[^"'\s]*$""", text[:found.end() - 1])[0]
    if "/" not in word and not re.search(r"/\s*$", before):
        return False  # a word by itself is a command
    return any((root / word).is_dir() for root in near) or "/" not in word and any(p.is_dir() for root in near for p in root.glob(f"*/{word}"))


def script(argv: list[str], here: Path, rules: dict) -> str:
    """The heavy program a script starts, by its text; its own tests only talk about it."""
    name = os.path.basename(argv[0])
    runs = name in hooklib.SHELLS or re.fullmatch(r"python[\d.]*|node", name)
    word = next((a for a in argv[1:] if not a.startswith("-")), "") if runs and not {"-m", "-c", "-e"} & set(argv[1:2]) else "" if runs else argv[0]
    path = here / os.path.expanduser(os.path.expandvars(word))
    if not word or path.suffix not in (".sh", ".py", ".js", ".mjs") or path.name.startswith("test") or set(ABOUT) & set(argv[1:]):
        return ""
    try:
        text = path.read_text(encoding="utf-8") if path.stat().st_size <= LARGEST else ""
    except (OSError, ValueError):
        return ""
    if wrappers.MACHINE in text:
        return ""
    if any(fnmatch.fnmatch(str(path), f"*/{mask.lstrip('/')}") for mask in rules["heavy_scripts"]):
        return path.name
    if path.suffix == ".sh":
        return next((n for inner, _ in hooklib.commands(text, here, False) if (n := heavy(inner, rules))), "")
    if not rules["heavy_programs"] or not STARTS.search(text):
        return ""
    names = re.finditer(rf"""["'/](?:{'|'.join(map(re.escape, rules["heavy_programs"]))})["']""", text, re.I)
    return next((m[0].strip("\"'/") for m in names if not is_folder(text, m, [here, path.parent])), "")


def decide(data: dict) -> str | None:
    if os.environ.get("UML_ROLE") not in hooklib.AGENT_ROLES:
        return None
    rules = machine_rules.load(hooklib.state_dir())
    wrappers_inside, wrappers.of_machine = wrappers.of_machine, lambda argv: ("", [])  # what stands behind `run --` is let through, so it is not opened here
    cmd = str((data.get("tool_input") or {}).get("command") or "")
    for argv, here in hooklib.bash_commands(hooklib.with_values(data)):
        does = wrappers_inside(argv)[0]
        if does in ("run", "take") and MADE_UP.search(cmd) and "UML_STATE=" not in cmd:
            return "UML_HEAT_LEVEL, UML_LOAD_PER_CORE and UML_DISK_FREE_GB are for tests with a UML_STATE of their own: heavy work goes by the real numbers"
        if does == "take" and TAKEN.search(cmd) and not set(ABOUT) & set(argv):
            return None
        if does != "run" and (name := heavy(argv, rules) or script(argv, here, rules)):
            return (f"NOTHING of this command was run, files it was to write are not there either. Heavy work ({name}) runs one at a time on this computer, and not while it is hot. Put the command behind the queue, in the background: "
                    'python3 "$UML_HUB/tools/dispatch/machine.py" run --for "<what it is, in plain words>" -- <the same command>. '
                    f"It starts at once when nothing is in the way; otherwise it waits by itself and the person sees it on the page. Code 75 — not started, repeat later. "
                    "A couple of minutes at most — add --short: it goes before the long ones. Until then go on with light work. A line of several commands: `… take --for \"<what>\" && <commands>`")
    return None


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("heat-guard", decide))
