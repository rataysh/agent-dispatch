"""Test kit of the role hooks: run a hook as Claude Code does (JSON on stdin), read its decision."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HOOKS = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS.parents[1] / "tools/dispatch/testdata"))
import demo  # noqa: E402,F401  publishing places of a made-up workshop


def sh(cwd, *args):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


def side_by_side(fn, items):
    """[fn(item), …] in four threads: each call is a process of its own and only reads."""
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(fn, items))


def git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    sh(path, "git", "init", "-b", "main")
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        sh(path, "git", "config", k, v)
    return path


def copy_hub(dest: Path) -> Path:
    """A made-up workshop with the real hooks and dispatcher code: for tests that change what lies next to a hook."""
    skip = shutil.ignore_patterns("test*", "__pycache__")
    for rel in (".claude/hooks", "tools/dispatch"):
        shutil.copytree(HOOKS.parents[1] / rel, dest / rel, ignore=skip)
    return dest


class HookCase(unittest.TestCase):
    folder = HOOKS  # a stack keeps its hooks in stacks/<stack>/hooks
    hook = ""
    maxDiff = None

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=os.path.realpath("/var/tmp"))  # not /tmp: scope-guard lets temp through
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.state = self.tmp / "state"
        (self.state / "runs").mkdir(parents=True)
        (self.state / "dispatcher.json").write_text('{"session_id": "D"}')

    def call(self, payload, role=None, session="S", raw=None, **env):
        """Reason of the denial or None; the hook must always exit 0."""
        base = {k: v for k, v in os.environ.items() if not k.startswith(("UML_", "CLAUDE_PROJECT"))}
        base.update(UML_STATE=str(self.state), **env)
        if role:
            base["UML_ROLE"] = role
        body = raw if raw is not None else json.dumps({"session_id": session, "cwd": str(self.tmp), **payload})
        p = subprocess.run([sys.executable, "-B", str(self.folder / self.hook)], input=body, text=True,
                           capture_output=True, env=base, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.stderr = p.stderr
        if not p.stdout.strip():
            return None
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        return out["permissionDecisionReason"]

    def bash(self, command, role="lead", cwd=None, **kw):
        return self.call({"tool_name": "Bash", "cwd": str(cwd or self.tmp), "tool_input": {"command": command}}, role, **kw)

    def write(self, path, role="lead", tool="Write", extra=None, **kw):
        return self.call({"tool_name": tool, "tool_input": {"file_path": str(path)}, **(extra or {})}, role, **kw)

    def assert_fails_closed(self):
        """Unreadable input: no for an agent, a warning for an ordinary chat. Input the guard understands but has nothing to say on passes."""
        for raw in ("", "{"):
            self.assertIn("the guard failed", self.call({}, "lead", raw=raw), raw)
            self.assertIsNone(self.call({}, None, raw=raw), raw)
            self.assertIn("skipped", self.stderr)
        for raw in ("[]", '{"tool_name": "Write", "tool_input": {}}'):
            self.assertIsNone(self.call({}, "lead", raw=raw), raw)
