"""dispatch-guard: an agent must not pose as the dispatcher. hub-hook.sh, old Python: a guard that did not work denies."""
from pathlib import Path
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HOOKS, HookCase, side_by_side  # noqa: E402
import hooklib  # noqa: E402

DISPATCH = "tools/dispatch/dispatch"


class DispatchGuardTests(HookCase):
    hook = "dispatch-guard.py"

    def test_variables_of_the_launch_stay(self):
        commands = [f"env -u UML_ROLE {DISPATCH} approve r merge go", f"UML_ROLE= {DISPATCH} approve r merge go", f"env -i {DISPATCH} inbox",
                    f"unset UML_ROLE; python3 {DISPATCH} approve r merge go", f"env --unset=UML_RUN {DISPATCH} answer 1 go",
                    f"export UML_ROLE=x && {DISPATCH} merge r --no-checks", f"D={DISPATCH}; env -u UML_ROLE $D approve r merge go",
                    f"bash <<< 'UML_ROLE= {DISPATCH} approve r merge go'"]
        for cmd, why in zip(commands, side_by_side(self.bash, commands)):
            with self.subTest(cmd=cmd):
                self.assertIn("must not pose as the dispatcher", why or "")
        fine = [f"{DISPATCH} merge", '"$UML_HUB/tools/dispatch/dispatch" merge', "env -u UML_ROLE python3 -m unittest", f"UML_STATE=/tmp/s {DISPATCH} status",
                f"git commit -m 'env -u UML_ROLE {DISPATCH}'", f"grep -n UML_ROLE= {DISPATCH}.md"]
        for cmd, why in zip(fine, side_by_side(self.bash, fine)):
            with self.subTest(cmd=cmd):
                self.assertIsNone(why)
        self.assertIsNone(self.bash(commands[0], role=None))

    def test_consents_are_not_written_by_hand(self):
        s = self.state
        for cmd in (f"echo '{{}}' > {s}/runs/r.json", f"echo x >>{s}/asks.json", f"cp /tmp/a.json {s}/runs/r.json", "sed -i '' s/a/b/ $UML_STATE/runs/r.json",
                    f"printf PASS | tee {s}/validation/r.md", f"rm {s}/dispatcher.json", f"cd {s}/runs && mv /tmp/a r.json",
                    "rm -rf $UML_STATE/snapshots", "touch $UML_STATE/off", "cp /tmp/x $UML_STATE/core/tools/dispatch/dispatch", f"rm {s}/terms/a", f"rm {s}/watcher.json",
                    f"echo 1 > {s}/sent/r.json"):
            with self.subTest(cmd=cmd):
                self.assertIn("written only by dispatch itself", self.bash(cmd) or "")
        for cmd in (f"cat {s}/runs/r.json", f"cp {s}/runs/r.json /tmp/a.json", f"sed -n 1,5p {s}/runs/r.json", f"echo x > {s}/status/r.md", f"ls {s}/runs 2>/dev/null"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd))
        body = {"tool_name": "Bash", "agent_id": "a1", "tool_input": {"command": f"echo PASS > {s}/validation/r.md"}}
        self.assertIsNone(self.call(body, "lead"), "the validator subagent")

    def runs(self):
        for name in ("me-1", "other-1"):
            (self.state / f"runs/{name}.json").write_text("{}")

    def test_files_of_other_agents_and_the_whole_state(self):
        self.runs()
        for cmd in ("echo x > $UML_STATE/status/other-1.md", "rm $UML_STATE/reports/other-1.md", "rm $UML_STATE/reports/*.md", "echo x >> $UML_STATE/briefs/other-1.md", "echo x >> $UML_STATE/briefs/me-1.md",
                    "echo x > $UML_STATE/cleanup.json", "rm -rf $UML_STATE/kept", "rm $UML_STATE/own-work", "rm $UML_STATE/merge.lock", "rm -rf $UML_STATE", "rm -rf $UML_STATE/*", "rm -rf $UML_STATE/status",
                    "rm -rf $UML_STATE/..", "mv $UML_STATE /var/tmp/x"):
            with self.subTest(cmd=cmd):
                self.assertIn("dispatch-guard", self.bash(cmd, UML_RUN="me-1") or "", cmd)
        for cmd in ("echo x > $UML_STATE/status/me-1.md", "echo x > $UML_STATE/reports/me-1.md", "cp a.png $UML_STATE/reports/pic.png", "echo x > $UML_STATE/reports/me-1-windows.md", "echo x > $UML_STATE/plans/me-1.md",
                    "rm $UML_STATE/plans/me-*", "echo x > $UML_STATE/problems/2026-12-24-lead-x.md", "cat $UML_STATE/status/other-1.md", "ls $UML_STATE/*", "rm -rf build"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd, UML_RUN="me-1"), cmd)

    def test_writes_of_a_program_in_the_command(self):
        self.runs()
        for code in ("open('$UML_STATE/runs/me-1.json', 'w').write('{}')", "import os; open(os.environ['UML_STATE'] + '/runs/me-1.json', mode='a')", "from pathlib import Path; p = Path('$UML_STATE') / 'runs' / 'me-1.json'; p.write_text('{}')",
                     "from pathlib import Path; Path('$UML_STATE/runs/me-1.json').open('w')", "import os; os.remove('$UML_STATE/runs/me-1.json')", "import shutil; shutil.rmtree('$UML_STATE')"):
            for cmd in (f'python3 -c "{code}"', f"python3 - <<E\n{code}\nE"):
                with self.subTest(cmd=cmd):
                    self.assertIn("dispatch-guard", self.bash(cmd, UML_RUN="me-1") or "", cmd)
        for code in ("print(open('$UML_STATE/runs/me-1.json').read())", "open('$UML_STATE/status/me-1.md', 'w').write('x')", "open('out.txt', 'w')"):
            self.assertIsNone(self.bash(f'python3 -c "{code}"', UML_RUN="me-1"), code)

    def test_strange_input(self):
        self.assert_fails_closed()


class BrokenGuardTests(HookCase):
    """A dead guard is not a permission."""

    def hub_hook(self, project, *, hub, path=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("UML_", "CLAUDE_PROJECT"))}
        env.update(UML_ROLE="lead", UML_STATE=str(self.state), CLAUDE_PROJECT_DIR=str(project), **({"PATH": path} if path else {}))
        return subprocess.run(["/bin/sh", str(hub / "tools/agent-hooks/hub-hook.sh"), "git-guard.py"], env=env, capture_output=True, text=True, timeout=30,
                              input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push -f"}, "cwd": str(self.tmp)}))

    def test_settings_of_a_project_switch_nothing_off(self):
        project = self.tmp / "p"
        (project / ".claude").mkdir(parents=True)
        (project / ".claude/settings.json").write_text('{"_comment": "/.claude/hooks/git-guard.py"}')
        self.assertIn('"deny"', self.hub_hook(project, hub=HOOKS.parents[1]).stdout)
        self.assertEqual(self.hub_hook(HOOKS.parents[1], hub=HOOKS.parents[1]).stdout, "", "in the root its own settings have already run the guard")

    def test_guard_that_did_not_start_denies(self):
        hub = self.tmp / "hub"
        (hub / "tools/agent-hooks").mkdir(parents=True)
        (hub / "tools/agent-hooks/hub-hook.sh").write_text((HOOKS.parents[1] / "tools/agent-hooks/hub-hook.sh").read_text())
        self.assertEqual(self.hub_hook(self.tmp, hub=hub).returncode, 2, "no file of the guard")
        (hub / ".claude/hooks").mkdir(parents=True)
        (hub / ".claude/hooks/git-guard.py").write_text("raise SystemExit(1)\n")
        out = self.hub_hook(self.tmp, hub=hub)
        self.assertEqual(out.returncode, 2, "2 is the only code that denies the call")
        self.assertIn("the guard did not start", out.stderr)

    def test_old_python_is_named(self):
        old = "/usr/bin/python3"
        said = subprocess.run([old, "-c", "import sys; print(sys.version_info < (3, 10))"], capture_output=True, text=True).stdout.strip() if Path(old).exists() else ""
        if said != "True":
            self.skipTest("no old Python")
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.tmp), "UML_STATE": str(self.state)}
        for name in ("git-guard", "secret-guard", "scope-guard", "publish-guard", "dispatch-guard", "git-behind-guard", "edit-guard"):
            for who, sid, denied in ((dict(UML_ROLE="lead"), "S", True), ({}, "D", True), ({}, "S", False)):
                with self.subTest(name=name, who=who, sid=sid):
                    p = subprocess.run([old, "-B", str(HOOKS / f"{name}.py")], env={**env, **who}, capture_output=True, text=True, timeout=30,
                                       input=json.dumps({"tool_name": "Bash", "session_id": sid, "tool_input": {"command": "git push --force"}}))
                    self.assertEqual((p.returncode, '"deny"' in p.stdout), (0, denied), p.stderr)
                    self.assertIn("3.10", json.loads(p.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if denied else p.stderr)

    def test_here_documents_are_read(self):
        for cmd in ("env bash <<EOF\ngit push -f\nEOF", "bash <<< 'git push -f'", "bash <<<'git push -f'"):
            self.assertIn(["git", "push", "-f"], [argv for argv, _ in hooklib.commands(cmd)], cmd)


if __name__ == "__main__":
    unittest.main()
