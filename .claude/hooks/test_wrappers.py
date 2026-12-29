"""wrappers.py: a command started by another one is judged by every guard as if it were written directly."""
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase, side_by_side  # noqa: E402
from hooklib import commands  # noqa: E402

# %s — the command
LINES = ("npx -c '%s'", "npx --call='%s'", "npx --call '%s'", "npx --cal='%s'", "npx -y -p x -c '%s'", "npm exec -c '%s'", "npm exec --call '%s'", "npm x --call='%s'", "npm --call='%s' exec",
         "npx npm@10 exec -c '%s'", "corepack pnpm exec -c '%s'", "node /opt/npm-cli.js exec -c '%s'", "NPX -c '%s'", "npx -c 'cd lib; %s'", "npx -c \"sh -c '%s'\"", "npx -c \"npx -c '%s'\"",
         "sh -c \"npx -c '%s'\"", "echo \"$(npx -c '%s')\"", "script -qc '%s' /dev/null", "parallel '%s' ::: 1", "parallel ::: '%s'", "find . -exec npx -c '%s' ;", "npx concurrently 'x y' '%s'",
         "git rebase -x '%s' main", "git -C . rebase --exec='%s' main", "git submodule foreach '%s'", "npx cross-env-shell '%s'",
         "npx -yc '%s'", "npm exec -yc '%s'", "npm -yc '%s' exec", "npx --foo 3 -c '%s'", "npx some-tool -c '%s'", "script /dev/null -c '%s'", "script -c '%s'", "script --command='%s' log",  # the audit of 0.4.6
         "git bisect run sh -c '%s'", "git submodule foreach sh -c '%s'", "npx nodemon --exec '%s'")
WORDS = ("npx %s", "npx -y %s", "npx --foo 3 %s", "npm exec -- %s", "npm --prefix lib exec -- %s", "pnpm exec %s", "pnpm -r exec %s", "pnpm %s", "yarn exec %s", "yarn workspace lib exec %s", "bun x %s",
         "xargs %s", "xargs -0 %s", "xargs -I {} %s", "xargs -0n1 -P4 %s", "find . -name x -exec %s \\;", "find . -execdir sh -c '%s' \\;", "script -q log %s", "arch -x86_64 %s", "setsid -w %s",
         "parallel -j 2 %s ::: 1", "npx cross-env A=1 %s", "npx dotenv -e .env -- %s", "dotenv -e .env %s", "npx dotenvx run -- %s", "time -p %s", "git bisect run %s", "arch -x86_64 xargs env A=1 %s")


class SeenTests(unittest.TestCase):
    def test_a_command_inside_a_wrapper_is_seen(self):
        for form in (*LINES, *WORDS):
            with self.subTest(form=form):
                argvs = [argv for argv, _ in commands(form % "git push -f", "/r")]
                self.assertTrue(any(a[:3] == ["git", "push", "-f"] for a in argvs), argvs)

    def test_a_command_written_inside_code_is_seen(self):
        for cmd in ("""python3 -c 'import os; os.system("git push -f")'""", """python3 -c 'import subprocess as s; s.run(["git", "push", "-f"], check=True)'""",
                    """python3 -Bc "import subprocess; subprocess.check_output('git push -f', shell=True)\"""", """python3.12 -c 'from subprocess import run; run(args=("git", "push", "-f"))'""",
                    """python3 -c 'import os; os.execvp("git", ["git", "push", "-f"])'""", """env A=1 python -c 'import os; os.system(f"git push -f {1}")'""",
                    """node -e 'require("child_process").execSync("git push -f")'""", """node -e 'require("child_process").spawnSync("git", ["push", "-f"])'"""):
            with self.subTest(cmd=cmd):
                self.assertTrue(any(a[:3] == ["git", "push", "-f"] for a, _ in commands(cmd, "/r")), commands(cmd, "/r"))
        for cmd in ("""python3 -c 'print("git push -f")'""", """python3 -c 'x = ["git", "push"]'""", """python3 tool.py -c 'import os; os.system("ls")'""", """node -e 'console.log("git push")'""",
                    "python3 -c 'not python at all ('", "python3 -c"):
            with self.subTest(cmd=cmd):
                self.assertFalse(any(a[:2] == ["git", "push"] for a, _ in commands(cmd, "/r")))

    def test_a_command_put_together_in_code_is_seen(self):
        for code in ("import os\nos.system('git ' + 'push -f')", "import os\nc = 'git push -f'\nos.system(c)", "import subprocess as s\ns.run('git push -f'.split())", "import subprocess as s, shlex\ns.run(shlex.split('git push -f'))",
                     "import os\nos.system(' '.join(['git', 'push', '-f']))", "import subprocess as s\ns.run(['git'] + ['push', '-f'])", "import subprocess as s\nx = ['push', '-f']\ns.run(['git', *x])"):
            for cmd in (f'python3 -c "{code}"', f"python3 - <<'E'\n{code}\nE", f"cd /r && python3 <<E\n{code}\nE\nls", f"python3 -B - <<-'E' | cat\n{code}\nE"):
                with self.subTest(cmd=cmd):
                    self.assertTrue(any(a[:3] == ["git", "push", "-f"] for a, _ in commands(cmd, "/r")), commands(cmd, "/r"))
        self.assertTrue(any(a[:3] == ["git", "push", "-f"] for a, _ in commands("node <<'E'\nrequire('child_process').execSync('git push -f')\nE", "/r")))
        self.assertTrue(any(a[:3] == ["git", "push", "-f"] for a, _ in commands("npx nodemon --exec='git push -f'", "/r")))

    def test_text_given_to_a_program_is_not_its_code(self):
        code = "import os\nos.system('git push -f')"
        for cmd in (f"python3 tool.py <<'E'\n{code}\nE", f"cat > a.py <<'E'\n{code}\nE", f"python3 -m json.tool <<'E'\n{code}\nE", f"cat <<'A'\npython3 - <<'E'\n{code}\nE\nA", f"python3 -c 'import sys' <<'E'\n{code}\nE",
                    f"cat > notes.md <<'A'\npython3 - <<'E'\n{code}\nE\nA"):
            with self.subTest(cmd=cmd):
                self.assertFalse(any(a[:2] == ["git", "push"] for a, _ in commands(cmd, "/r")), commands(cmd, "/r"))
        self.assertIn((["ls"], Path("/r")), commands(f"python3 - <<'E'\n{code}\nE\nls", "/r"))

    def test_odd_code_does_not_hang_or_break_the_guard(self):
        began = time.monotonic()
        for cmd in ("node -e '" + "exec(\"a\", [" * 20000 + "'", "python3 -c '" + "(" * 5000 + "'", "python3 -c '" + "-" * 50000 + "1'",
                    "python3 -c 'a = b + b; b = a + a; run(a)'", "python3 -c 'run(" + "+".join(["x"] * 3000) + ")'", "python3 - <<E\n" * 3000,
                    "python3 -c '" + "; ".join(f"a{i + 1} = a{i} + a{i}" for i in range(40)) + "; a0 = str(1); run(a40)'"):
            commands(cmd, "/r")
        self.assertLess(time.monotonic() - began, 4)

    def test_words_of_an_ordinary_command_are_not_a_command(self):
        for cmd in ("npx jest -c git push", "npx jest -- git push", "npm run lint git push", "npm test -- git push", "yarn lint git push", "npm install git push", "pnpm add git push",
                    "find . -name git -exec grep push {} +", "npx prettier --check git push", "npx -c 'echo git push'", "xargs grep git push", "xargs -I git grep push", "script git push", "git log --grep 'git push'",
                    "npm test -c 'git push'", "npm run lint -c 'git push'", "npm test -- -c 'git push'", "npx jest -c 'git push'", "npx jest -- -c 'git push'", "npm exec -- jest -c 'git push'", "yarn jest -c 'git push'",
                    "yarn test -c 'git push'", "npx npm test -- -c 'git push'", "script -q /dev/null jest -c 'git push'"):
            with self.subTest(cmd=cmd):
                self.assertFalse(any(a[:2] == ["git", "push"] for a, _ in commands(cmd, "/r")), commands(cmd, "/r"))

    def test_script_of_macos_keeps_the_command_with_its_own_c(self):
        for cmd in ("script -q /dev/null git -c a=b push -f", "script -t 0 /dev/null git -c a=b push -f"):
            self.assertIn((["git", "-c", "a=b", "push", "-f"], Path("/r")), commands(cmd, "/r"), cmd)

    def test_a_long_chain_of_unclear_options_does_not_multiply(self):
        chain = " ".join(f"npx --u{i}" for i in range(16))
        self.assertLess(len(commands(chain + " git push -f", "/r")), 500)
        self.assertTrue(any(a[:2] == ["git", "push"] for a, _ in commands("npx --u0 npx --u1 npx --u2 git push -f", "/r")))

    def test_the_folder_of_the_manager_is_followed(self):
        for cmd in ("corepack pnpm -C a exec git status", "pnpm -C a exec git status", "pnpm --dir=a exec git status", "yarn --cwd a exec git status", "npx -c 'cd a && git status'"):
            self.assertIn((["git", "status"], Path("/r/a")), commands(cmd, "/r"), cmd)


class EveryGuard(HookCase):
    def denied(self, hook, command, forms, **kw):
        self.hook = hook
        for form, said in zip(forms, side_by_side(lambda f: self.bash(f % command, **kw), forms)):
            with self.subTest(hook=hook, form=form):
                self.assertIn(f"[{hook[:-3]}]", said or "")

    some = ("npx -c '%s'", "npm exec --call='%s'", "find . -exec %s \\;", "xargs -0 %s", "npx dotenv -- %s")

    def test_git_guard(self):
        self.denied("git-guard.py", "git push --force", (*LINES[:4], *self.some))
        self.denied("git-guard.py", "git -c a=b push -f", ("script -q /dev/null %s",))
        self.denied("git-guard.py", "git commit --no-verify -m x", self.some)
        self.denied("git-guard.py", "git push", self.some, UML_PLAIN="/x")
        self.denied("git-guard.py", "gh pr merge 1", self.some, UML_PLAIN="/x")
        self.denied("git-guard.py", "GIT_DIR=/r/.git git commit -m x", ("npx -c '%s'", "sh -c '%s'"))
        for cmd in ("npx -c 'git status'", "npx -c 'git push origin wt/x'", "npx -c 'eslint .'", "find . -exec git log {} \\;"):
            self.assertIsNone(self.bash(cmd), cmd)
        self.assertIsNone(self.bash("npx -c 'git push -f'", role=None))

    def test_dispatch_guard(self):
        self.denied("dispatch-guard.py", "cp a " + str(self.state / "runs/r1.json"), self.some)
        self.denied("dispatch-guard.py", "UML_ROLE= tools/dispatch/dispatch list", ("npx -c '%s'",))

    def test_launch_guard(self):
        self.denied("subagent-model-guard.py", "claude -p hi", self.some)
        self.denied("subagent-model-guard.py", "npx @openai/codex@latest exec hi", ("%s", "agent-term terminal create --command '%s'"))
        self.denied("subagent-model-guard.py", "npx -y @anthropic-ai/claude-code -p hi", ("%s",))
        for cmd in ("npx @openai/codex --version", "npx -c 'claude mcp list'", "npx jest -c claude", "npm test -c claude", "npm install claude", "command -v claude"):
            self.assertIsNone(self.bash(cmd), cmd)


if __name__ == "__main__":
    unittest.main()
