"""Shell parsing shared by git-guard and publish-guard."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hooklib import commands, with_values  # noqa: E402


def argvs(cmd):
    return [argv for argv, _ in commands(cmd, "/r")]


class CommandsTests(unittest.TestCase):
    def test_separators_wrappers_and_nesting(self):
        for cmd in ("cd x && git push -f", "A=1 env B=2 git push -f", "timeout 60 git push -f | tail -5",
                    "sh -c 'git push -f'", 'bash -lc "cd y; git push -f"', 'echo "$(git push -f)"', "eval 'git push -f'",
                    "if true; then git push -f; fi", "echo a\ngit push -f 2>&1 | cat", "git \\\n push -f", "(git push -f)",
                    "bash <<EOF\ngit push -f\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertTrue(any(a[:3] == ["git", "push", "-f"] for a in argvs(cmd)), argvs(cmd))

    def test_text_is_not_a_command(self):
        for cmd in ("echo 'git push -f'", 'git commit -m "no git push -f; please"', "cat <<'EOF'\ngit push -f\nEOF",
                    "ls # don't git push -f", 'git commit -m "$(cat <<\'EOF\'\ngit push -f\nEOF\n)"'):
            with self.subTest(cmd=cmd):
                self.assertFalse(any(a[:2] == ["git", "push"] for a in argvs(cmd)), argvs(cmd))

    def test_cd_is_followed(self):
        self.assertEqual(commands("cd a && git status", "/r")[-1], (["git", "status"], Path("/r/a")))

    def test_a_value_made_by_a_command_is_not_put_in(self):
        """N=$($D request …) was cut at the space, and "$($D" stood in place of $N: a command that is not there."""
        said = with_values({"tool_input": {"command": "D=/x/dispatch; N=$($D request a); $D start --request $N"}})["tool_input"]["command"]
        self.assertTrue(said.endswith("/x/dispatch start --request $N"), said)


if __name__ == "__main__":
    unittest.main()
