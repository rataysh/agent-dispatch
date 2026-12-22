"""Tests for subagent-model-guard.py: real JSON on stdin, decision read from stdout.

Run:  python3 -B .claude/hooks/test_subagent_model_guard.py
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HOOK = Path(__file__).resolve().parent / "subagent-model-guard.py"
REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(HOOK.parent))
from hook_testkit import copy_hub  # noqa: E402

START = "mcp__ccd_session__start_session"


def run(tool, tool_input, project=REPO, hook=HOOK):
    event = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project))
    proc = subprocess.run(
        [sys.executable, "-B", str(hook)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    if proc.returncode != 0:
        raise AssertionError("hook exit {0}: {1}".format(proc.returncode, proc.stderr))
    if not proc.stdout.strip():
        return None
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    return out["permissionDecision"], out["permissionDecisionReason"]


def worker_session(**extra):
    """A start_session call without model."""
    call = {
        "initiation": "user_asked",
        "context": "fresh",
        "use_worktree": True,
        "effort": "medium",
        "wake_when_done": True,
        "title": "worker 1",
        "prompt": "You are the worker of task /abs/work/e/tasks/1-a.md of epic e.",
        "background": "x" * 90,
    }
    call.update(extra)
    return call


class StartSessionTests(unittest.TestCase):
    def test_incident_call_without_model_is_denied(self):
        decision = run(START, worker_session())
        self.assertEqual("deny", decision[0])
        self.assertIn("model", decision[1])

    def test_context_omitted_counts_as_fresh(self):
        call = worker_session()
        del call["context"]
        self.assertEqual("deny", run(START, call)[0])

    def test_own_initiative_without_model_is_denied(self):
        self.assertEqual("deny", run(START, worker_session(initiation="own_initiative"))[0])

    def test_explicit_model_passes(self):
        for model in ["claude-opus-5-5", "claude-sonnet-x", "opus"]:
            with self.subTest(model=model):
                self.assertIsNone(run(START, worker_session(model=model)))

    def test_blank_model_is_denied(self):
        self.assertEqual("deny", run(START, worker_session(model="  "))[0])

    def test_calls_that_cannot_take_a_model_pass(self):
        self.assertIsNone(run(START, worker_session(context="fork")))
        self.assertIsNone(run(START, worker_session(target="cloud")))
        self.assertIsNone(run(START, {"initiation": "offer", "title": "x"}))
        self.assertIsNone(run(START, {"proposal_id": "task_ab12cd34"}))


class AgentTests(unittest.TestCase):
    def test_general_purpose_without_model_is_denied(self):
        self.assertEqual("deny", run("Agent", {"prompt": "x"})[0])
        self.assertEqual("deny", run("Agent", {"prompt": "x", "subagent_type": "general-purpose"})[0])
        self.assertEqual("deny", run("Task", {"prompt": "x"})[0])

    def test_explicit_model_passes(self):
        for model in ["opus", "sonnet", "haiku"]:
            with self.subTest(model=model):
                self.assertIsNone(run("Agent", {"prompt": "x", "model": model}))

    def hub(self):
        """A made-up workshop: one agent of its own, one of the stack ``engine``."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        hub = copy_hub(Path(tmp.name) / "hub")
        for rel in (".claude/agents/scribe.md", "stacks/engine/agents/judge.md", "stacks/web/agents/other.md"):
            (hub / rel).parent.mkdir(parents=True)
            (hub / rel).write_text("---\nmodel: opus\n---\n", encoding="utf-8")
        return hub, hub / ".claude/hooks" / HOOK.name

    def test_project_agents_with_frontmatter_model_pass(self):
        hub, hook = self.hub()
        self.assertIsNone(run("Agent", {"prompt": "x", "subagent_type": "scribe"}, hub, hook))
        # agents of one project or one stack do not exist in the hub root
        for kind in ["judge", "no-such"]:
            with self.subTest(kind=kind):
                self.assertEqual("deny", run("Agent", {"prompt": "x", "subagent_type": kind}, hub, hook)[0])

    def test_fork_passes(self):
        self.assertIsNone(run("Agent", {"prompt": "x", "subagent_type": "fork"}))

    def test_project_agent_without_model_line_is_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / ".claude" / "agents"
            folder.mkdir(parents=True)
            (folder / "bare.md").write_text("---\nname: bare\neffort: medium\n---\nbody\n", encoding="utf-8")
            (folder / "pinned.md").write_text("---\nname: pinned\nmodel: opus\n---\n", encoding="utf-8")
            self.assertEqual("deny", run("Agent", {"subagent_type": "bare"}, project=tmp)[0])
            self.assertIsNone(run("Agent", {"subagent_type": "pinned"}, project=tmp))

    def test_hub_agents_are_seen_from_a_game_folder(self):
        _, hook = self.hub()
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(run("Agent", {"prompt": "x", "subagent_type": "scribe"}, tmp, hook))
            self.assertEqual("deny", run("Agent", {"prompt": "x", "subagent_type": "no-such"}, tmp, hook)[0])

    def test_stack_agents_are_seen_by_the_projects_of_that_stack(self):
        _, hook = self.hub()
        for kind, seen in [("engine", True), ("web", False), ("no-such", False), ("../engine", False)]:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "PROJECT.md").write_text("---\nkind: {0}   # comment\n---\n".format(kind), encoding="utf-8")
                answer = run("Agent", {"prompt": "x", "subagent_type": "judge"}, tmp, hook)
                self.assertEqual(seen, answer is None)

    def test_high_effort_needs_the_owner(self):
        for effort in ("high", "xhigh", "max"):
            with self.subTest(effort=effort):
                call = {"prompt": "x", "model": "opus", "effort": effort}
                self.assertIn("effort", run("Agent", call)[1])
                call["prompt"] = "The owner asked for effort " + effort
                self.assertIsNone(run("Agent", call))
        self.assertIsNone(run("Agent", {"prompt": "x", "model": "opus", "effort": "medium"}))
        self.assertEqual("deny", run(START, worker_session(model="opus", effort="high"))[0])


class ScopeTests(unittest.TestCase):
    def test_other_tools_pass(self):
        self.assertIsNone(run("Bash", {"command": "ls"}))
        self.assertIsNone(run("mcp__ccd_session__get_session", {"id": "x"}))

    def test_bad_input_is_silent(self):
        for raw in ["", "not json", "[]", json.dumps({"tool_name": "Agent", "tool_input": "x"})]:
            with self.subTest(raw=raw):
                proc = subprocess.run(
                    [sys.executable, "-B", str(HOOK)], input=raw, capture_output=True, text=True, timeout=10
                )
                self.assertEqual(0, proc.returncode)
                self.assertEqual("", proc.stdout.strip())


if __name__ == "__main__":
    unittest.main()
