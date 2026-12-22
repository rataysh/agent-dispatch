"""The guard of English: real commits and pushes with the hooks on, and a folder of a person where they are off."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
WORD = "".join(map(chr, (0x43F, 0x440, 0x438)))  # letters of another alphabet, by number: the guard reads this file too


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        self.repo = self.tmp / "repo"
        self.git("init", "-q", "--bare", "-b", "main", str(self.tmp / "origin.git"), cwd=self.tmp)
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.tmp)
        for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false"), ("core.hooksPath", str(HERE / "hooks"))):
            self.git("config", key, value)
        self.git("remote", "add", "origin", str(self.tmp / "origin.git"))
        self.write("a.txt", "größe, ελληνικά, 日本語, don\u02bct\n")  # other languages are not this guard's business
        self.assertEqual(self.commit("First"), "")
        self.assertEqual(self.push(), "")

    def git(self, *args, cwd=None):
        p = subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env, capture_output=True, text=True)
        return "" if p.returncode == 0 else p.stderr or p.stdout or "failed"

    def write(self, name, text):
        (self.repo / name).write_text(text, encoding="utf-8")
        self.git("add", "-A")

    def commit(self, message, *more):
        return self.git("commit", "-q", "-m", message, *more)

    def push(self, *what):
        return self.git("push", "-q", "origin", *(what or ("main",)))

    def check(self, *args, stdin=""):
        p = subprocess.run([sys.executable, "-B", str(HERE / "check.py"), *args], cwd=self.repo, env=self.env, input=stdin, capture_output=True, text=True)
        return p.returncode, p.stderr


class TestHooks(Case):
    def test_commit(self):
        self.write("b.txt", f"one\ntwo {WORD}\n")
        self.assertIn("b.txt: line 2", self.commit("Second"))
        self.write("b.txt", "one\n")
        self.assertIn("commit message, line 3", self.commit(f"Second\n\n{WORD}"))
        self.assertEqual(self.commit("Second"), "")
        (self.tmp / "message").write_text(f"Third\n# {WORD}\n", encoding="utf-8")  # git's own hints under the message
        self.assertEqual(self.check("message", str(self.tmp / "message"))[0], 0)
        self.write(f"{WORD}.txt", "one\n")
        self.assertIn("file name", self.commit("Third"))

    def test_push_reads_every_commit(self):
        """A commit made without the hooks and hidden by the next one stays in the history, so it does not leave."""
        self.write("b.txt", WORD)
        self.commit("Second", "--no-verify")
        self.write("b.txt", "one\n")
        self.assertEqual(self.commit("Third"), "")
        self.assertIn("b.txt: line 1", self.push())
        self.git("reset", "-q", "--soft", "origin/main")
        self.assertEqual(self.commit("Second"), "")
        self.assertEqual(self.push(), "")

    def test_push_of_names_and_messages(self):
        self.commit(WORD, "--no-verify", "--allow-empty")
        self.assertIn("commit message", self.push())
        self.git("reset", "-q", "--hard", "origin/main")
        self.git("branch", WORD)
        self.assertIn("branch or tag", self.push(WORD))
        self.assertEqual(self.push("main:other"), "")
        self.assertEqual(self.push("--delete", "other"), "")

    def test_removing_is_allowed(self):
        self.write(f"{WORD}.txt", WORD)
        self.commit("Second", "--no-verify")
        self.git("rm", "-q", "--", f"{WORD}.txt")
        self.assertEqual(self.commit("Remove"), "")

    def test_binary_files_are_skipped(self):
        (self.repo / "x.bin").write_bytes(b"\0" + WORD.encode())
        self.git("add", "-A")
        self.assertEqual(self.commit("Second"), "")

    def test_off_by_default(self):
        """The folder of a person: nobody turned the hooks on, any language is fine."""
        self.git("config", "--unset", "core.hooksPath")
        self.write(f"{WORD}.md", WORD)
        self.assertEqual(self.commit(WORD), "")
        self.assertEqual(self.push(), "")


class TestCommand(Case):
    def test_history_and_text(self):
        self.assertEqual(self.check("commits", "HEAD")[0], 0)
        self.commit(WORD, "--no-verify", "--allow-empty")
        self.assertEqual(self.check("commits", "HEAD")[0], 1)
        self.assertEqual([self.check("text", t)[0] for t in ("Fix the button", WORD)], [0, 1])

    def test_a_failure_is_not_a_pass(self):
        for args in (("commits", "nosuch"), ("message", "nosuch"), ("nosuch",), ()):
            with self.subTest(args=args):
                self.assertEqual(self.check(*args)[0], 2)


if __name__ == "__main__":
    unittest.main()
