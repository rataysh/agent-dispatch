"""Behavior checks with a fake PATH and root; run with python3 -m unittest discover -s tools/lab-doctor."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
FAKE_BIN = HERE / "testdata" / "fake-bin"
SKILLS = ["dispatch", "retro", "script-failure-fix"]


class LabDoctorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name).resolve()
        self.home = root / "home"
        self.home.mkdir()
        self.bin = root / "bin"
        shutil.copytree(FAKE_BIN, self.bin, symlinks=True)
        (self.bin / "python3").symlink_to(sys.executable)
        self.repo = root / "repo"
        (self.repo / "tools/lab-doctor").mkdir(parents=True)
        self.script = self.repo / "tools/lab-doctor/lab-doctor.sh"
        shutil.copy2(HERE / "lab-doctor.sh", self.script)
        hooks = self.repo / "tools/agent-hooks"
        hooks.mkdir()
        (hooks / "test_hooks.py").write_text("import os, sys\nsys.exit(int(os.environ.get('FAKE_HOOKS_EXIT', '0')))\n")
        guards = self.repo / ".claude/hooks"
        guards.mkdir(parents=True)
        (guards / "test_fake_guard.py").write_text(
            "import os, unittest\nclass T(unittest.TestCase):\n"
            "    def test_exit(self):\n        self.assertEqual(os.environ.get('FAKE_GUARDS_FAIL'), None)\n")
        gc = self.repo / "tools/worktree-gc"
        gc.mkdir()
        (gc / "worktree_gc.py").write_text(
            "import os, sys\nassert '--summary' in sys.argv\nprint('7 worktree, 4.3 GB, can remove 5 (3.1 GB)')\n"
            "sys.exit(int(os.environ.get('FAKE_GC_EXIT', '0')))\n")
        for skill in SKILLS:
            source = self.repo / ".claude/skills" / skill
            source.mkdir(parents=True)
            (source / "SKILL.md").write_text("skill")

    def tearDown(self):
        self.temp.cleanup()

    def run_doctor(self, **extra):
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.home), "LANG": "C.UTF-8", "ORCA_BIN": str(self.bin / "orca")}
        env.update(extra)
        result = subprocess.run([str(self.script)], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return {line[:25].strip(): line[26:].split(None, 1) for line in result.stdout.splitlines()}

    def assert_status(self, lines, name, status, detail=None):
        self.assertIn(name, lines)
        self.assertEqual(lines[name][0], status, lines[name])
        if detail is not None:
            self.assertIn(detail, lines[name][1])

    def test_happy_path(self):
        lines = self.run_doctor()
        self.assert_status(lines, "gh", "ok", "Logged in to github.com")
        self.assert_status(lines, "claude", "missing")
        self.assert_status(lines, "orca", "missing", "ORCA_BIN")
        self.assert_status(lines, "python3", "ok", "Python 3")
        self.assert_status(lines, "hook-contracts", "ok")
        self.assert_status(lines, "hook-guards", "ok")
        self.assertNotIn("hook-runtime", lines)
        for skill in SKILLS:
            self.assert_status(lines, f"skill {skill}", "ok")
        self.assert_status(lines, "disk-free", "info")
        self.assert_status(lines, "worktrees", "info", "7 worktree, 4.3 GB, can remove 5")

    def test_broken_environment(self):
        (self.repo / ".claude/skills/dispatch/SKILL.md").unlink()
        lines = self.run_doctor(HOME=str(self.home / "absent"), FAKE_HOOKS_EXIT="1", FAKE_GC_EXIT="1",
                                FAKE_GUARDS_FAIL="1")
        self.assert_status(lines, "hook-contracts", "error", "test_hooks.py")
        self.assert_status(lines, "hook-guards", "error", ".claude/hooks")
        self.assert_status(lines, "skill dispatch", "missing", "SKILL.md")
        self.assert_status(lines, "skill retro", "ok")
        self.assert_status(lines, "worktrees", "unknown", "worktree_gc.py")

    def test_old_python_is_an_error(self):
        (self.bin / "python3").unlink()
        (self.bin / "python3").write_text("#!/bin/sh\n[ \"$1\" = --version ] && echo Python 3.9.6 && exit 0\nexit 1\n")
        (self.bin / "python3").chmod(0o755)
        self.assert_status(self.run_doctor(), "python3", "error", "Python 3.9.6, 3.12 is needed")

    def test_own_terminals_do_not_need_orca(self):
        tool = self.repo / "tools/dispatch/terminals.py"
        tool.parent.mkdir()
        tool.write_text("import os, sys\nif sys.argv[1] == 'kind': print('own')\nelse: print('answer of check'); sys.exit(int(os.environ.get('FAKE_BUILT', '0')))\n")
        lines = self.run_doctor()
        self.assert_status(lines, "agent-term", "ok", "answer of check")
        self.assertNotIn("orca", lines)
        self.assert_status(self.run_doctor(FAKE_BUILT="1"), "agent-term", "missing", "answer of check")

    def test_each_stack_adds_its_lines(self):
        for name in ("one", "two"):
            stack = self.repo / "stacks" / name
            stack.mkdir(parents=True)
            (stack / "doctor.sh").write_text(f'say {name}-tool ok "$ROOT"\n')
        (self.repo / "stacks/bare").mkdir()
        lines = self.run_doctor()
        self.assert_status(lines, "one-tool", "ok", str(self.repo))
        self.assert_status(lines, "two-tool", "ok")
        self.assert_status(lines, "worktrees", "info")


if __name__ == "__main__":
    unittest.main()
