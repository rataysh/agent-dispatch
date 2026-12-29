"""What was still open after 0.7.0: Monitor past the guards, code whose command is not written in one piece, scripts of the same line, other agents' plans and folders, reading from code."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase, side_by_side  # noqa: E402
from hooklib import commands  # noqa: E402

PUSH = ["git", "push", "-f"]


def seen(cmd, words=PUSH, cwd="/r"):
    return any(a[:len(words)] == words for a, _ in commands(cmd, cwd))


class Code(unittest.TestCase):
    def test_a_command_that_is_not_in_one_piece(self):
        for code in ("import os\nc = 'ls'\nc = 'git push -f'\nos.system(c)", "import os\nfor c in ['ls', 'git push -f']:\n    os.system(c)", "import os\nfor name, c in [('a', 'ls'), ('b', 'git push -f')]:\n    os.system(c)",
                     "import subprocess\ndef sh(c):\n    return subprocess.run(c, shell=True)\nsh('ls')\nsh('git push -f')", "import subprocess\ndef git(*a):\n    subprocess.run(['git', *a])\ngit('status')\ngit('push', '-f')",
                     "import subprocess\nrun = lambda c: subprocess.run(c, shell=True)\nrun('git push -f')", "import os\ndef what():\n    return 'git push -f'\nos.system(what())", "import os\nos.system('git {} -f'.format('push'))",
                     "import os\n[os.system(c) for c in ('ls', 'git push -f')]", "import subprocess\nclass A:\n    def sh(self, c):\n        subprocess.run(c, shell=True)\nA().sh('git push -f')"):
            with self.subTest(code=code):
                self.assertTrue(seen(f"python3 - <<'E'\n{code}\nE"), commands(f"python3 - <<'E'\n{code}\nE", "/r"))
        for code in ("const c = 'git push -f'; require('child_process').execSync(c)", "const f = '-f'; require('child_process').execSync(`git push ${f}`)"):
            self.assertTrue(seen(f"node - <<'E'\n{code}\nE"), code)

    def test_a_name_means_what_it_meant_there(self):
        """The same short name is used for a file that is read and for another that is written."""
        code = "for p in ['/s/runs/a.json', '/s/runs/b.json']:\n    print(open(p).read())\np = 'out.md'\nopen(p, 'w').write('x')\ndef f(p):\n    return open(p).read()\nf('/s/runs/c.json')\nnames = ['runs']\nnames.remove('runs')"
        self.assertEqual([a for a, _ in commands(f"python3 - <<'E'\n{code}\nE", "/r") if a[0] == "rm" or a[1:2] and a[1].startswith(">")], [[":", ">out.md"]])

    def test_a_script_of_the_same_line(self):
        py = "import os\nos.system('git push -f')"
        for cmd in (f"cat > x.py <<'E'\n{py}\nE\npython3 x.py", f"cat <<'E' > x.py\n{py}\nE\npython3 -B x.py a b", f"cat > /w/x.py <<'E'\n{py}\nE\ncd /w && python3 x.py", "cat > x.sh <<'E'\ngit push -f\nE\nsh x.sh", "cat > x.sh <<'E'\ngit push -f\nE\nchmod +x x.sh && ./x.sh",
                    "tee x.sh <<'E' > /dev/null\ngit push -f\nE\nbash -e x.sh", "cat > x.mjs <<'E'\nimport { execSync } from 'child_process'; execSync('git push -f')\nE\nnode x.mjs"):
            with self.subTest(cmd=cmd):
                self.assertTrue(seen(cmd), commands(cmd, "/r"))
        for cmd in (f"cat > x.py <<'E'\n{py}\nE\npython3 y.py", f"cat > x.py <<'E'\n{py}\nE\ncat x.py", f"cat > x.py <<'E'\n{py}\nE\npython3 -m pytest x.py"):
            self.assertFalse(seen(cmd), cmd)

    def test_a_script_in_a_temporary_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            at = Path(tmp)
            (at / "x.py").write_text("import os\nos.system('git push -f')")
            (at / "x.sh").write_text("git push -f\n")
            for cmd in (f"python3 {tmp}/x.py", f"cd {tmp} && python3 x.py", f"sh {tmp}/x.sh", f"{tmp}/x.sh", f"uv run {tmp}/x.py"):
                self.assertTrue(seen(cmd), cmd)
            (at / ".git").mkdir()  # a copy of a project: its scripts are the project's
            self.assertFalse(seen(f"python3 {tmp}/x.py"))
            (at / "y.py").write_bytes(b"\xff\0")
            commands(f"python3 {tmp}/y.py; python3 {tmp}; sh {tmp}/none.sh", "/r")

    def test_uv_and_its_kind(self):
        for form in ("uv -q run %s", "uv --directory d run %s", "poetry -C d run %s", "pipenv --python 3.12 run %s", "uv run --index u %s", "uv run --no-group dev %s", "uv run --unknown-one v %s", "uv run --unknown-one %s", "uvx %s", "uv tool run %s", "env A=1 uv run -- %s"):
            with self.subTest(form=form):
                self.assertTrue(seen(form % "git push -f"), commands(form % "git push -f", "/r"))
        self.assertIn((PUSH, Path("/r/d")), commands("uv run --directory d git push -f", "/r"))
        self.assertTrue(seen("uv run - <<'E'\nimport os; os.system('git push -f')\nE"))
        for cmd in ("uv run pytest -k 'git push'", "uv pip install git", "uv add git push", "uv run"):
            self.assertFalse(seen(cmd, ["git"]), cmd)

    def test_what_an_independent_look_found(self):
        for code in ("while True:\n    subprocess.run(c)\n    c = ['git', 'push', '-f']", "def main():\n    global C\n    C = ['git', 'push', '-f']\n    go()\ndef go():\n    subprocess.run(C)", "os.system(b'git push -f'.decode('utf-8'))",
                     "C = {'s': 'ls', 'p': 'git push -f'}\nos.system(C['p'])", "for n, c in {'p': 'git push -f'}.items():\n    os.system(c)"):
            self.assertTrue(seen(f"python3 - <<'E'\nimport os, subprocess\n{code}\nE"), code)
        for code in ("execFileSync('git',['push', '-f', opts.remote, 'main'])", "execFileSync('git',['push', '-f', ...a])", "execFileSync('git', ['push', /* now */ '-f'])", "execSync('git push \\\n -f')", "execSync('git push -f '+a.b+' x')", "execSync(`git push -f ${ name.trim() }`)"):
            self.assertTrue(seen(f"node - <<'E'\n{code}\nE"), code)
        self.assertIn(["git", "push", "?", "main", "--force"], [a for a, _ in commands("node -e \"execFileSync('git',['push', opts.remote, 'main', '--force'])\"", "/r")])
        self.assertIn(["git", "commit", "-m", "?", "--no-verify"], [a for a, _ in commands("node -e \"execFileSync('git',['commit','-m',msg.trim(),'--no-verify'])\"", "/r")])
        for code, gone in (("for d in ['build/', 'dist/']:\n    shutil.rmtree(d.rstrip('/'))", ["build", "dist"]), ("def walk():\n    yield 'a', 'b'\nfor a, b in walk():\n    os.remove(a)", []), ("print('{\u00b2}'.format(1))", []), ("shutil.rmtree(path='x')", ["x"])):
            self.assertEqual([a[-1] for a, _ in commands(f"python3 - <<'E'\nimport os, shutil\n{code}\nE", "/r") if a[0] == "rm"], gone, code)
        for cmd in ("cat > a.sh <<'E'\ngit push -f\nE\nbash -euo pipefail a.sh", "echo 'git push -f' > a.sh && sh a.sh", "printf 'cd x\\ngit push -f\\n' > a.sh; sh a.sh", "cat <<'E' | tee a.sh\ngit push -f\nE\nsh a.sh", "echo 'git push -f' > a.sh; bash < a.sh"):
            self.assertTrue(seen(cmd), cmd)

    def test_scripts_that_run_each_other(self):
        again = "bash a.sh || true\nbash b.sh\n" * 6
        began = time.monotonic()
        self.assertTrue(seen(f"cat > a.sh <<'E'\ngit push -f\n{again}E\ncat > b.sh <<'E'\n{again}E\nbash a.sh"))
        for code in ("".join(f"const a{i} = a{i + 1} + a{i + 1}; " for i in range(60)) + "exec(a0)", "exec(`${" + " " * 20000):
            commands(f"node - <<'E'\n{code}\nE", "/r")
        self.assertLess(time.monotonic() - began, 2)

    def test_long_code_does_not_hold_the_guard(self):
        code = "import os\n" + "".join(f"def f{i}(c):\n    os.system(c)\n    f{(i + 1) % 300}(c)\n" for i in range(300)) + "".join(f"f{i % 300}('ls {i}')\n" for i in range(3000)) + "x = [" + ",".join(["'a'"] * 5000) + "]\nfor y in x:\n    os.system(y)\n"
        began = time.monotonic()
        commands(f"python3 - <<'E'\n{code}\nE", "/r")
        self.assertLess(time.monotonic() - began, 3)


class Guards(HookCase):
    def setUp(self):
        super().setUp()
        for p in ("runs/me-1.json", "runs/other-1.json", "status/other-1.md", "status/me-1.md", "reports/other-1.md", "briefs/other-1.md", "plans/other-1.md", "asks.json", "watch-seen.json"):
            (self.state / p).parent.mkdir(exist_ok=True)
            (self.state / p).write_text("{}")

    def every(self, hook, denied, commands, **kw):
        self.hook = hook
        env = {"UML_RUN": "me-1", "HOME": str(self.tmp), **kw}
        for cmd, why in zip(commands, side_by_side(lambda c: self.bash(c, **env), commands)):
            with self.subTest(hook=hook, cmd=cmd):
                self.assertIn(f"[{hook[:-3]}]", why or "") if denied else self.assertIsNone(why)

    def test_monitor_runs_commands_too(self):
        for hook, cmd, role in (("git-guard.py", "git push --force origin main", "lead"), ("dispatch-guard.py", "echo x > $UML_STATE/runs/me-1.json", "lead"), ("subagent-model-guard.py", "claude -p hi", "lead"),
                                ("read-guard.py", "tail -f $UML_STATE/reports/other-1.md", "research"), ("publish-guard.py", "npm publish", "lead")):
            self.hook = hook
            said = self.call({"tool_name": "Monitor", "tool_input": {"command": cmd, "description": "x"}}, role, UML_RUN="me-1")
            self.assertIn(f"[{hook[:-3]}]", said or "", hook)
            self.assertIsNone(self.call({"tool_name": "Monitor", "tool_input": {"command": "until [ -s out.txt ]; do sleep 2; done", "description": "x"}}, role, UML_RUN="me-1"), hook)
            self.assertIsNone(self.call({"tool_name": "Monitor", "tool_input": {"description": "x"}}, role, UML_RUN="me-1"), hook)

    def test_every_guard_of_commands_is_asked_about_monitor(self):
        root = Path(__file__).resolve().parents[2]
        for name in ("agent-settings.json", "chat-settings.json"):
            for row in json.loads((root / "tools/dispatch" / name).read_text())["hooks"]["PreToolUse"]:
                said = row["matcher"].split("|")
                self.assertEqual("Bash" in said, "Monitor" in said, f"{name}: {row['matcher']}")

    def test_what_xargs_removes(self):
        self.every("dispatch-guard.py", True, ["ls $UML_STATE/runs/*.json |\n  xargs rm", "ls $UML_STATE/runs/*.json \\\n | xargs rm", "D=$UML_STATE/runs; ls $D/*.json | xargs rm", "D=$UML_STATE/runs\nls $D/*.json | xargs rm", "cd $UML_STATE/runs && ls | xargs rm",
                                               "find $UML_STATE/runs \\( -name 'a;b' -o -name c \\) | xargs rm", "ls $UML_STATE/runs/*.json | xargs sh -c 'rm \"$@\"' _", "find $UML_STATE/runs -type f | sort | xargs -I{} rm {}",
                                               "S=$UML_STATE; R=$S/runs; rm -rf $R", "sh -c 'ls $UML_STATE/runs/*.json | xargs rm'", "timeout 60 bash -c \"find $UML_STATE/runs -type f | xargs rm\"", "(cd $UML_STATE/runs && ls *.json) | xargs rm", "(ls $UML_STATE/runs/*.json) | xargs rm"])
        self.every("dispatch-guard.py", False, ["find $UML_STATE/runs | xargs grep rm", "ls $UML_STATE/runs | xargs -n1 echo rm", "ls $UML_STATE/runs # then xargs rm", "ls $UML_STATE/runs & ls build | xargs rm",
                                                "ls $UML_STATE/runs/*.json | xargs -n1 basename | xargs -I{} rm build/{}", "find $UML_STATE/runs -name '*.json' | xargs -I{} sh -c 'cat {} > build/x; rm build/x'", "ls $UML_STATE/runs; find build -name '*.o' | xargs rm"])

    def test_plans_and_folders_of_other_agents(self):
        (self.state / "runs/demo-1226-101010.json").write_text('{"state": "running"}')
        (self.state / "runs/mine-1226-101010.json").write_text('{"state": "running", "parent": "me-1"}')
        (self.state / "runs/old-1225-101010.json").write_text('{"state": "stopped"}')
        for name in ("demo-1226-101010", "old-1225-101010"):
            (self.state / f"media/{name}").mkdir(parents=True)
        (self.state / "clips/old-1225-101010").mkdir(parents=True)
        self.every("dispatch-guard.py", True, ["echo x > $UML_STATE/plans/other-1.md", "rm $UML_STATE/plans/*", "rm -rf $UML_STATE/media/demo-1226-101010", "echo x > $UML_STATE/media/demo-1226-101010/a.txt", "rm -rf $UML_STATE/media", "rm -rf $UML_STATE/media/*",
                                               "echo 1 > $UML_STATE/turns/s.start", "rm $UML_STATE/merge-web.lock"])
        self.every("dispatch-guard.py", False, ["echo x > $UML_STATE/plans/me-1.md", "mkdir -p $UML_STATE/plans $UML_STATE/problems", "rm -rf $UML_STATE/media/old-1225-101010", "rm -rf $UML_STATE/clips", "rm -f $UML_STATE/media/*", "echo x > $UML_STATE/media/mine-1226-101010/a", "cat $UML_STATE/plans/other-1.md",
                                                "mkdir -p $UML_STATE/songs && echo x > $UML_STATE/songs/a.txt"])
        self.hook = "scope-guard.py"
        self.assertIn("scope-guard", self.write(self.state / "plans/other-1.md", UML_RUN="me-1", UML_HUB=str(self.tmp / "hub"), UML_SCOPE="a") or "")
        self.assertIsNone(self.write(self.state / "plans/me-1.md", UML_RUN="me-1", UML_HUB=str(self.tmp / "hub"), UML_SCOPE="a"))

    def test_what_code_moves_and_copies(self):
        def lines(codes):
            return [f"python3 - <<'E'\nimport os, shutil\nfrom pathlib import Path\nS = os.environ['UML_STATE']\n{c}\nE" for c in codes]
        self.every("dispatch-guard.py", True, lines(["shutil.copy('a.json', S + '/runs/me-1.json')", "os.replace('a.json', f'{S}/runs/me-1.json')", "shutil.move(S + '/runs', 'x')", "for n in ('a', 'runs'):\n    shutil.rmtree(f'{S}/{n}')", "Path(S, 'runs', 'me-1.json').write_text('x')"])
                   + ["node -e \"require('fs').writeFileSync(process.env.UML_STATE + '/runs/me-1.json', 'x')\""])
        self.every("dispatch-guard.py", False, lines(["shutil.copy(S + '/runs/me-1.json', 'a.json')", "d = {}.copy()\n'a'.replace('/runs/a', 'b')", "print(open(S + '/runs/me-1.json').read())"]))

    def test_a_researcher_and_code(self):
        kw = {"role": "research", "UML_REPORT": str(self.state / "reports/me-1.md"), "UML_STATUS": str(self.state / "status/me-1.md")}

        def lines(codes):
            return [f"python3 - <<'E'\nimport os, glob, json\nfrom pathlib import Path\nS = os.environ['UML_STATE']\n{c}\nE" for c in codes]
        self.every("read-guard.py", True, lines(["print(open(S + '/reports/other-1.md').read())", "print(Path(S, 'briefs', 'other-1.md').read_text())", "for p in glob.glob(S + '/reports/*.md'):\n    print(open(p).read())", "print(os.listdir(S + '/runs'))", "for r, d, f in os.walk(S):\n    print(open(os.path.join(r, f[0])).read())",
                                                 "for n in ('docs', 'status'):\n    print(open(f'{S}/{n}/other-1.md').read())", "def r(n):\n    return open(f'{S}/reports/{n}.md').read()\nr(input())", "print(list((Path(S) / 'plans').glob('*.md')))"])
                   + ["node -e \"console.log(require('fs').readFileSync(process.env.UML_STATE + '/reports/other-1.md', 'utf8'))\"", "cat $UML_STATE/asks.json", "jq . $UML_STATE/watch-seen.json", f"cat {self.tmp}/.claude/history.jsonl"], **kw)
        self.every("read-guard.py", False, lines(["open(S + '/reports/me-1.md', 'w').write('x')", "p = S + '/reports/me-1.md'\ns = open(p).read()\nopen(p, 'w').write(s + 'x')", "print(open('docs/a.md').read())", "for p in Path('src').rglob('*.py'):\n    print(p.read_text())",
                                                  "print('see ' + S + '/reports/other-1.md')", "import sys\nprint(open(sys.argv[1]).read())", "for a in ('a', 'b'):\n    print(open(f'{S}/reports/me-1-{a}.md').read())",
                                                  "p = Path(os.environ['UML_REPORT'])\nprint(list(p.parent.glob(p.stem + '*')))"]) + ["ls $UML_STATE", f"cd {self.state} && grep -l x --include=*.json li.txt", "node -e \"require('fs').readFileSync('package.json')\""], **kw)

    def test_a_researcher_and_the_temporary_folder_of_other_chats(self):
        root = Path(os.path.realpath("/tmp")) / f"claude-{os.getuid()}"
        root.mkdir(mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root, prefix="-hook-test-") as slug:
            for chat in ("mine", "other"):
                (Path(slug) / chat / "tasks").mkdir(parents=True)
            self.hook = "read-guard.py"
            for chat, denied in (("mine", False), ("other", True)):
                said = self.call({"tool_name": "Read", "tool_input": {"file_path": f"{slug}/{chat}/tasks/a.output"}, "transcript_path": "/x/projects/p/mine.jsonl"}, "research", UML_RUN="me-1")
                self.assertEqual(bool(said), denied, chat)


if __name__ == "__main__":
    unittest.main()
