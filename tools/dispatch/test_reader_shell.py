"""A Claude researcher's commands cannot open the journals of other chats, whatever script they run; only token sums leave them."""
import json
import os
import shlex
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import closed_places  # noqa: E402
import test_agents  # noqa: E402

MINE, OTHER = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
SECRET = "words of another chat"
MAC = unittest.skipUnless(sys.platform == "darwin", "the rules are of the macOS sandbox")


def answer(mid, model, day, **usage):
    return json.dumps({"type": "assistant", "timestamp": f"{day}T12:00:00Z", "message": {"id": mid, "model": model, "content": SECRET, "usage": usage}}) + "\n"


class Reader(test_agents.Start):
    def setUp(self):
        super().setUp()
        self.home = Path(os.path.realpath(self.tmp.name)) / "home"
        self.claude, self.codex = self.home / ".claude", self.home / ".codex"
        self.chats = self.claude / "projects/-some-project"
        for f in (self.chats / f"{OTHER}.jsonl", self.chats / f"{MINE}.jsonl", self.chats / MINE / "tool-results/a.txt", self.chats / OTHER / "tool-results/a.txt",
                  self.codex / "sessions/2026/12/26/rollout-x.jsonl", self.codex / "history.jsonl", self.claude / "history.jsonl"):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(answer("m1", "claude-opus-5-6", "2026-12-20", input_tokens=5, output_tokens=7))
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude), "CODEX_HOME": str(self.codex)})
        patch.start()
        self.addCleanup(patch.stop)

    def environment(self, role="research", agent="claude"):
        """The variables the program is started with; the wrapper is taken from this repository."""
        _, _, argv = self.launch(agent, role)
        env = dict(w.split("=", 1) for w in argv[:argv.index({"claude": "claude", "codex": "codex"}[agent])])
        return {**os.environ, **env, "CLAUDE_CODE_SESSION_ID": MINE}

    def shell(self, command, env):
        """As Claude Code runs a command: through the prefix when there is one, with its own setup around it."""
        whole = f"true && eval {shlex.quote(command)} < /dev/null && pwd -P >| /dev/null"
        prefix = env.get("CLAUDE_CODE_SHELL_PREFIX")
        return subprocess.run([prefix, whole] if prefix else ["/bin/sh", "-c", whole], text=True, capture_output=True, env=env, timeout=60)

    def script(self, path):
        """The researcher's own script: the path is not in the command."""
        f = self.copy / "sum.py"
        f.write_text(f"print(open({str(path)!r}).read())\n")
        return f"{shlex.quote(sys.executable)} {shlex.quote(str(f))}"


@MAC
class JournalsAreClosed(Reader):
    def test_a_script_does_not_open_other_chats(self):
        env = self.environment()
        for path in (self.chats / f"{OTHER}.jsonl", self.chats / OTHER / "tool-results/a.txt", self.claude / "history.jsonl",
                     self.codex / "sessions/2026/12/26/rollout-x.jsonl", self.codex / "history.jsonl"):
            with self.subTest(path=path):
                p = self.shell(self.script(path), env)
                self.assertNotIn(SECRET, p.stdout)
                self.assertIn("Operation not permitted", p.stderr)

    def test_a_journal_is_not_moved_out_or_linked(self):
        env, there = self.environment(), self.chats / f"{OTHER}.jsonl"
        for how in ("mv", "ln", "cp"):
            self.shell(f"{how} {shlex.quote(str(there))} {shlex.quote(str(self.copy / how))}", env)
            self.assertFalse((self.copy / how).exists(), how)
        self.assertTrue(there.exists())

    def test_what_a_researcher_needs_stays_open(self):
        env = self.environment()
        for path in (self.chats / f"{MINE}.jsonl", self.chats / MINE / "tool-results/a.txt"):
            self.assertIn(SECRET, self.shell(self.script(path), env).stdout, path)
        for name in ("UML_STATUS", "UML_REPORT"):
            self.assertEqual(self.shell(f'echo fine > "${name}" && cat "${name}"', env).stdout, "fine\n", name)
        self.assertIn("Storm", self.shell('cat "$UML_BRIEF"', env).stdout)
        self.assertEqual(self.shell("ps -p $$ -o pid= | wc -l", env).stdout.strip(), "1")
        self.assertEqual(self.shell("exit 7", env).returncode, 7)

    def test_the_shell_is_the_one_the_line_is_written_for(self):
        env = self.environment()
        for shell, says in (("zsh", "zsh"), ("bash", "bash"), ("", "other")):
            line = (f"source {self.claude}/shell-snapshots/snapshot-{shell}-1-a.sh 2>/dev/null || true && " if shell else "") + \
                'eval \'if [ -n "$ZSH_VERSION" ]; then echo zsh; elif [ -n "$BASH_VERSION" ] && ! shopt -qo posix; then echo bash; else echo other; fi\''
            p = subprocess.run([env["CLAUDE_CODE_SHELL_PREFIX"], line], text=True, capture_output=True, env=env, timeout=60)
            self.assertEqual(p.stdout.strip(), says, p.stderr)

    def test_a_chat_the_task_names_is_open_but_not_all_of_them(self):
        named = self.chats / f"{OTHER}.jsonl"
        self.task.write_text(f"Nobody reads {self.claude}/projects as a whole. Look at `{named}`.")
        env = self.environment()
        self.assertIn(SECRET, self.shell(self.script(named), env).stdout)
        self.assertNotIn(SECRET, self.shell(self.script(self.chats / OTHER / "tool-results/a.txt"), env).stdout)

    def test_without_the_rules_nothing_runs(self):
        env = {**self.environment(), "UML_READER_RULES": "/no/such/file"}
        p = self.shell("echo ran", env)
        self.assertNotIn("ran\n", p.stdout)
        self.assertNotEqual(p.returncode, 0)

    def test_only_the_sums_leave(self):
        env = self.environment()
        for command in ('"$UML_HUB/tools/dispatch/dispatch" tokens --since 2026-12-01 --until 2026-12-31', "$UML_HUB/tools/dispatch/dispatch tokens --since=2026-12-01 --json",
                        '"$UML_HUB/tools/dispatch/dispatch" tokens --since 2026-12-01 --by-run', '"$UML_HUB/tools/dispatch/dispatch" tokens --pauses --since 2026-12-01 --json'):
            p = self.shell(command, env)
            self.assertIn("100.0%" if "--by-run" in command else "claude-opus-5-6", p.stdout, p.stderr)
            for private in (SECRET, OTHER, "some-project"):
                self.assertNotIn(private, p.stdout + p.stderr)
        for command in ('"$UML_HUB/tools/dispatch/dispatch" tokens; ' + self.script(self.chats / f"{OTHER}.jsonl"),
                        self.script(self.chats / f"{OTHER}.jsonl") + ' # "$UML_HUB/tools/dispatch/dispatch" tokens'):
            self.assertNotIn(SECRET, self.shell(command, env).stdout)


class OthersAreNotTouched(Reader):
    def test_leads_and_other_programs(self):
        for role, agent in (("lead", "claude"), ("lead", "codex"), ("research", "codex")):
            env = self.environment(role, agent)
            self.assertNotIn("CLAUDE_CODE_SHELL_PREFIX", env, (role, agent))
        self.assertIn(SECRET, self.shell(self.script(self.chats / f"{OTHER}.jsonl"), self.environment("lead")).stdout)

    def test_the_closed_list_is_one(self):
        self.environment()  # a start makes the state folder
        folders = closed_places.closed_folders(self.paths.state)
        self.assertTrue(set(closed_places.chat_folders()) <= set(folders))


if __name__ == "__main__":
    unittest.main()
