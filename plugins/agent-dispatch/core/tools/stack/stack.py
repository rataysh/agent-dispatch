#!/usr/bin/env python3
"""Connects a project to its stack: stacks/<kind>/ gives every project of that stack the same rules, skills, agents, hooks.

  link <project>                 symlinks in projects/<project>/.claude by `kind` of its PROJECT.md (safe to repeat)
  check                          every project of this checkout is linked; exit 1 and the list if not
"""
import argparse
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dispatch"))
from cards import parse_card  # noqa: E402

HUB = Path(__file__).resolve().parents[2]


class Refused(Exception):
    """A clear reason; printed without a traceback, exit 1."""


def stacks(hub: Path) -> list[str]:
    return sorted(p.parent.name for p in (hub / "stacks").glob("*/CLAUDE.md"))


def kind_of(project: Path) -> str:
    card = project / "PROJECT.md"
    if not card.is_file():
        raise Refused(f"no card {card}")
    return str(parse_card(card.read_text(encoding="utf-8")).get("kind") or "")


def wanted(hub: Path, project: Path, kind: str) -> dict[Path, str]:
    """Link path → relative target for everything the stack gives."""
    stack, root = hub / "stacks" / kind, project / ".claude"
    pairs = [(root / "settings.json", stack / "settings.json")]
    pairs += [(root / "skills" / p.parent.name, p.parent) for p in stack.glob("skills/*/SKILL.md")]
    pairs += [(root / "agents" / p.name, p) for p in stack.glob("agents/*.md")]
    real = Path(os.path.realpath(project)) / ".claude"
    return {link: os.path.relpath(target, real / link.relative_to(root).parent) for link, target in pairs if target.exists()}


def stack_links(hub: Path, project: Path) -> list[Path]:
    """Existing symlinks of the project that lead into stacks/, broken ones too."""
    base = os.path.realpath(hub / "stacks") + os.sep
    links = [p for p in (project / ".claude").glob("*") if p.is_symlink()]
    links += [p for d in ("skills", "agents") for p in (project / ".claude" / d).glob("*") if p.is_symlink()]
    return [p for p in links if os.path.realpath(p).startswith(base)]


def problems(hub: Path, project: Path, kind: str) -> list[str]:
    need = wanted(hub, project, kind)
    out = []
    for link, target in need.items():
        rel = link.relative_to(project).as_posix()
        if link.is_symlink():
            if os.readlink(link) != target:
                out.append(f"{rel}: leads to {os.readlink(link)}, must lead to {target}")
        elif not link.exists():
            out.append(f"{rel}: no link")
        elif link.name == "settings.json":
            out.append(f"{rel}: a file of its own hides the hooks of the stack — copy them into it from stacks/{kind}/settings.json or remove the file")
    return out + [f"{p.relative_to(project).as_posix()}: extra link" for p in stack_links(hub, project) if p not in need]


def link(hub: Path, project: Path) -> str:
    kind = kind_of(project)
    if kind not in stacks(hub):
        raise Refused(f"kind: {kind or 'not set'} — no such stack, there are: {', '.join(stacks(hub))}")
    need = wanted(hub, project, kind)
    for old in stack_links(hub, project):
        if old not in need or os.readlink(old) != need[old]:
            old.unlink()
    for path, target in need.items():
        if path.is_symlink() and not path.exists():
            path.unlink()
        if not path.is_symlink() and not path.exists():  # the project's own file wins
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(target)
    left = problems(hub, project, kind)
    if left:
        raise Refused("\n".join(left))
    return f"{project.name}: stack {kind}, links {len(need)}"


def check(hub: Path) -> list[str]:
    """Projects and stacks absent in a light copy are skipped."""
    out = []
    for card in sorted((hub / "projects").glob("*/PROJECT.md")):
        kind = kind_of(card.parent)
        if kind in stacks(hub):
            out += [f"{card.parent.name}/{p}" for p in problems(hub, card.parent, kind)]
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tools/stack/stack", description=__doc__.splitlines()[0])
    parser.add_argument("--hub", type=Path, default=HUB, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("link", help="connect a project to the stack named by kind in its PROJECT.md").add_argument("project")
    sub.add_parser("check", help="are all projects connected?")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "check":
            found = check(args.hub)
            print("\n".join(found) or "all projects are connected to their stacks")
            return 1 if found else 0
        print(link(args.hub, args.hub / "projects" / args.project))  # a name in projects/ or a path
    except Refused as error:
        print(f"stack: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
