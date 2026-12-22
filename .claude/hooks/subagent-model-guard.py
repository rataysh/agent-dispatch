#!/usr/bin/env python3
"""PreToolUse hook — every Claude subagent names its model; a separate agent starts only by `dispatch start`.

Why: a launch without ``model`` inherits the model of the chat that starts it, and a
costly chat silently gets costly workers (CLAUDE.md, the models of subagents).
The guard does not choose the model; it only refuses a launch that leaves it implicit, so an
explicit owner request for another model still passes.

Refused, nothing more:
- ``Agent`` (or the old name ``Task``) without ``model``, unless ``subagent_type`` is a project
  agent whose ``.claude/agents/*.md`` (of the session's project, its stack or the hub) sets ``model:``, or ``subagent_type`` is ``fork`` (a fork cannot take a model);
- ``mcp__ccd_session__start_session`` with ``initiation`` ``user_asked`` or ``own_initiative`` and
  a fresh context, run locally, without ``model``;
- either of them with ``effort`` high, xhigh or max, unless the prompt quotes the owner ("the owner
  asked for effort high"; other languages — `effort_by_owner` in the words files): medium by default. A fork, a cloud target, an ``offer`` card and a
  ``proposal_id`` start pass: the tool does not accept a model there.

- Bash of the dispatcher or of a launched agent (an ordinary chat passes) that starts a separate agent past
  `dispatch start`: `orca agent launch`, `orca orchestration worker-start`, `orca worktree create --agent`,
  `orca terminal create --command` (the same of `agent-term`) with claude, codex or agy, and these programs themselves (`claude -p`, `codex exec`…).
  Such an agent has no record in runs/ and the watcher does not see it.

Bad input exits 0 silently.

Test it without a session::

    printf '{"tool_name":"Agent","tool_input":{"prompt":"x"}}' | .claude/hooks/subagent-model-guard.py
"""
import json
import os
from pathlib import Path
import re
import sys

AGENT_TOOLS = {"Agent", "Task"}
START_SESSION = "mcp__ccd_session__start_session"
HINT = (
    "Without an explicit model a subagent inherits the model of this chat, which may cost more than Opus. "
    "Name the model by the rule on models of subagents in CLAUDE.md: Agent — model: \"opus\" "
    "(a simple task — \"sonnet\"); start_session — model = the Opus id (a simple task — the Sonnet id) "
    "and effort: \"medium\". Another model — only by the owner's word, also explicitly."
)


HIGH = {"high", "xhigh", "max"}


def agents_dirs():
    """Agents of the session's project, of its stack (``kind`` of PROJECT.md) and of the hub, in this order."""
    claude = Path(__file__).resolve().parent.parent
    root = os.environ.get("CLAUDE_PROJECT_DIR")
    if not root:
        return [claude / "agents"]
    kind = re.split(r"\s+#", frontmatter(Path(root) / "PROJECT.md").get("kind", ""))[0].strip("\"' ")
    stack = [claude.parent / "stacks" / kind / "agents"] if re.fullmatch(r"[\w-]+", kind) else []
    return [Path(root) / ".claude" / "agents", *stack, claude / "agents"]


def frontmatter(path):
    """Key/value lines between the first two `---` lines of an agent file."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    if not lines or lines[0].strip() != "---":
        return {}
    fields = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line and not line.startswith((" ", "\t")):
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip().strip("\"'")
    return fields


def agent_has_model(name, folders):
    """The first definition wins: the project's agent hides the hub's one of the same name."""
    for path in [p for f in folders if name and f.is_dir() for p in sorted(f.glob("*.md"))]:
        fields = frontmatter(path)
        if fields.get("name", path.stem) == name or path.stem == name:
            return bool(fields.get("model"))
    return False


def owner_said(prompt):
    """The words are loaded only for a high effort. Damaged words: nobody said it."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "dispatch"))
    try:
        import speech
        return bool(speech.local().effort_by_owner.search(prompt))
    except Exception:
        return False


def effort_problem(tool_input):
    effort = str(tool_input.get("effort") or "").strip().lower()
    if effort not in HIGH or owner_said(str(tool_input.get("prompt") or "")):
        return None
    return "effort: {0} — only by the owner's word (quote it in the prompt: \"the owner asked for effort {0}\")".format(effort)


def has_model(tool_input):
    model = tool_input.get("model")
    return isinstance(model, str) and model.strip() != ""


def agent_problem(tool_input, folders):
    if has_model(tool_input):
        return None
    kind = tool_input.get("subagent_type") or ""
    if kind == "fork" or agent_has_model(kind, folders):
        return None
    return "Agent{0} starts without model".format(" ({0})".format(kind) if kind else "")


def session_problem(tool_input):
    if tool_input.get("proposal_id"):
        return None
    if tool_input.get("initiation") not in ("user_asked", "own_initiative"):
        return None
    if tool_input.get("context", "fresh") != "fresh" or tool_input.get("target") == "cloud":
        return None
    if has_model(tool_input):
        return None
    return "start_session starts without model"


PROGRAMS = {  # subcommands that start no agent
    "claude": {"auth", "config", "doctor", "help", "install", "login", "logout", "mcp", "plugin", "plugins", "update"},
    "codex": {"completion", "debug", "doctor", "features", "help", "login", "logout", "mcp", "plugin", "sandbox", "update"},
    "agy": {"agent", "agents", "changelog", "conversations", "help", "install", "login", "logout", "mcp", "models",
            "plugin", "plugins", "update", "usage"},
}
INFO_FLAGS = {"--help", "-h", "--version", "-V", "-v"}
START_HINT = (
    "Only `tools/dispatch/dispatch start` starts an agent: otherwise it is not in the list of runs and the watcher does not wake "
    "the dispatcher. Command: `tools/dispatch/dispatch start --project <project|hub> --title \"<short>\" --task-file <file> "
    "--agent claude|codex|antigravity [--model <id>] --role lead|worker|research` (research — a study or an opinion: "
    "only a report). To write to a running one: `dispatch send <run> \"<text>\"`."
)


def option(args, name):
    """Value of `--name value` or `--name=value`, or None."""
    for i, a in enumerate(args):
        if a == name:
            return args[i + 1] if i + 1 < len(args) else ""
        if a.startswith(name + "="):
            return a[len(name) + 1:]
    return None


def launch_problem(argv, hooklib):
    """What starts an agent past `dispatch start`, or None."""
    name, args = os.path.basename(argv[0]), argv[1:]
    if INFO_FLAGS & set(args):
        return None
    if name in PROGRAMS:
        return None if args and args[0] in PROGRAMS[name] else "{0} directly".format(name)
    if name not in ("orca", "$ORCA_BIN", "${ORCA_BIN}", "agent-term", "$AGENT_TERM_BIN", "${AGENT_TERM_BIN}"):
        return None
    sub = tuple(a for a in args if not a.startswith("-"))[:2]
    if sub in (("agent", "launch"), ("orchestration", "worker-start")):
        return "orca " + " ".join(sub)
    if sub == ("worktree", "create") and option(args, "--agent") is not None:
        return "orca worktree create --agent"
    if sub == ("terminal", "create"):
        inner = hooklib.commands(option(args, "--command") or "")
        if any(launch_problem(a, hooklib) for a, _ in inner):
            return "orca terminal create with an agent"
    return None


def bash_problem(data):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import hooklib

    found = next((p for argv, _ in hooklib.bash_commands(data) if (p := launch_problem(argv, hooklib))), None)
    return found if found and hooklib.role(data) else None


def deny(reason, hint=HINT):
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "[subagent-model-guard] {0}. {1}".format(reason, hint),
        }
    }, ensure_ascii=False))


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(data, dict):
        return 0
    tool = data.get("tool_name") or ""
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    problem = None
    if tool == "Bash":
        try:
            started = bash_problem(data)
        except Exception as e:  # a hook never breaks the session
            print("[subagent-model-guard] check skipped: {0}".format(e), file=sys.stderr)
            return 0
        if started:
            deny("do not start an agent past the dispatcher: {0}".format(started), START_HINT)
        return 0
    if tool in AGENT_TOOLS:
        problem = agent_problem(tool_input, agents_dirs()) or effort_problem(tool_input)
    elif tool == START_SESSION:
        problem = session_problem(tool_input) or effort_problem(tool_input)
    if problem is not None:
        deny(problem)
    return 0


if __name__ == "__main__":
    sys.exit(main())
