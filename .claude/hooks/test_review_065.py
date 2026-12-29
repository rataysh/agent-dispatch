"""What the independent review of the guards of 0.6.5 found: a program in the line must not hide the command after it, a folder one copies into is not a folder destroyed, a mask is not a way past."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase, side_by_side  # noqa: E402
from hooklib import commands  # noqa: E402

PROGRAMS = ("python3 - <<'E'\nmask = 1 << bits\nprint(mask)\nE", "python3 - <<'E'\ntpl = 'cat <<EOF'\nE", "node - <<'JS'\nconst x = 1 << shift;\nJS", "python3 -c 'x = 1 << n\ny = 2'",
            "echo $((1 << n))", "((x = 1 << n))", "echo 'a <<EOF'", "cat <<'E'\nit's <<X\nE", "git commit -m \"$(cat <<'E'\nit's \"so\" (yes\nE\n)\"", "x=\"$(python3 - <<'E'\nprint(\")\")\nE\n)\"",
            "# don't <<E", "cat <<A <<B\n1\nA\n2\nB", "cat <<\\E\nx\nE")


class Seen(unittest.TestCase):
    def test_the_command_after_a_program_is_seen(self):
        for program in PROGRAMS:
            with self.subTest(program=program):
                self.assertIn(["git", "push", "-f"], [a for a, _ in commands(f"{program}\ngit push -f", "/r")])

    def test_a_program_given_with_words_of_its_own(self):
        code = "import os\nos.system('git push -f')"
        for form in ("python3 - arg <<'E'\n%s\nE", "python3 - \"$X\" <<'E'\n%s\nE", "python3 - 2>&1 <<'E'\n%s\nE", "cat <<'E' | python3 -\n%s\nE", "cat <<'E' | python3\n%s\nE", "python3 -W ignore - <<'E'\n%s\nE",
                     "x=\"$(python3 - <<'E'\n%s\nE\n)\""):
            with self.subTest(form=form):
                self.assertIn(["git", "push", "-f"], [a for a, _ in commands(form % code, "/r")])
        self.assertIn(["git", "push", "-f"], [a for a, _ in commands("cat <<'E' | sh\ngit push -f\nE", "/r")])

    def test_text_stays_text(self):
        for cmd in ("cat > a.md <<'E'\ngit push -f\nE", "git commit -m \"$(cat <<'E'\ngit push -f\nE\n)\"", "bash <<'E'\ncat <<'T'\ngit push -f\nT\nE", "python3 tool.py - <<'E'\nimport os; os.system('git push -f')\nE",
                    "python3 - <<'E'\ncmd = 'git push -f'\nassert guard.run(cmd)\nself.call(cmd)\nE"):
            with self.subTest(cmd=cmd):
                self.assertNotIn(["git", "push", "-f"], [a for a, _ in commands(cmd, "/r")])
        for cmd in ("import subprocess as sp\nsp.run('git push -f', shell=True)", "from subprocess import run\nrun('git push -f', shell=True)", "import subprocess\nsubprocess.call(['git', 'push', '-f'])"):
            self.assertIn(["git", "push", "-f"], [a for a, _ in commands(f"python3 - <<'E'\n{cmd}\nE", "/r")])


class Guards(HookCase):
    def setUp(self):
        super().setUp()
        for p in ("runs/me-1.json", "runs/other-1.json", "status/other-1.md", "status/me-1.md", "reports/other-1.md", "briefs/other-1.md", "plans/x.md"):
            (self.state / p).parent.mkdir(exist_ok=True)
            (self.state / p).write_text("{}")

    def every(self, hook, denied, commands, **kw):
        self.hook = hook
        env = {"UML_RUN": "me-1", "HOME": str(self.tmp), **kw}
        for cmd, why in zip(commands, side_by_side(lambda c: self.bash(c, **env), commands)):
            with self.subTest(hook=hook, cmd=cmd):
                self.assertIn(f"[{hook[:-3]}]", why or "") if denied else self.assertIsNone(why)

    def test_guards_see_past_a_program(self):
        p = PROGRAMS[0]
        self.every("git-guard.py", True, [f"{p}\ngit push --force origin main", f"{p}\ngit add -A && git commit --no-verify -m x"])
        self.every("dispatch-guard.py", True, [f"{p}\necho x > $UML_STATE/runs/me-1.json"])
        self.every("subagent-model-guard.py", True, [f"{p}\nclaude -p hi"])
        self.every("read-guard.py", True, [f"{p}\ncat $UML_STATE/reports/other-1.md"], role="research")

    def test_a_folder_copied_into_is_not_destroyed(self):
        fine = ["cp a.png $UML_STATE/reports/", "cp a.png $UML_STATE/reports", "rsync -a pics/ $UML_STATE/reports/", "mkdir -p $UML_STATE/reports", "mkdir -p $UML_STATE/status && echo x > $UML_STATE/status/me-1.md",
                "mkdir -p $UML_STATE", "mv out.txt ~/", "mv out.txt ~", "mv a.png $UML_STATE/reports/", "find build -name '*.o' -delete", "rm -rf ~/build/*", "python3 -c \"open('a\\0b','w')\""]
        self.every("dispatch-guard.py", False, fine)
        self.hook = "own-work-guard.py"
        for cmd, denied in (("cp a.png $UML_STATE/reports/", False), ("mkdir -p $UML_STATE/briefs", False), ("rm -rf ${UML_STATE:?}/runs", True)):
            why = self.call({"tool_name": "Bash", "prompt_id": "m1", "tool_input": {"command": cmd}}, None, session="D")
            self.assertEqual(bool(why), denied, f"{cmd}: {why}")
        self.every("dispatch-guard.py", True, ["cp other-1.md $UML_STATE/status/", "cp -r runs $UML_STATE/", "mv me-1.json $UML_STATE/runs/", "cp -t $UML_STATE/status other-1.md", "rsync -a --delete pics/ $UML_STATE/reports/",
                                               "mkdir $UML_STATE/off", "mv $UML_STATE/status x"])

    def test_other_spellings_of_the_state_folder(self):
        self.every("dispatch-guard.py", True, ['rm -rf "${UML_STATE:?}"', 'rm -rf "${UML_STATE:?}"/*', "rm -rf ${UML_STATE:-/x}/status", f"rm -rf {self.tmp}/*", "rm -rf $UML_STATE/{status,reports}", "rm $UML_STATE/status/{other-1,x}.md",
                                               "find $UML_STATE/status -name '*.md' -delete", "find $UML_STATE -delete", "echo x > ${UML_STATE:?}/runs/me-1.json"])
        self.every("dispatch-guard.py", False, ["find $UML_STATE/songs -name '*.md' -delete", "rm $UML_STATE/plans/{x,y}.md"])

    def test_a_researcher_and_masks(self):
        s, kw = self.state, {"role": "research", "UML_REPORT": str(self.state / "reports/me-1.md"), "UML_STATUS": str(self.state / "status/me-1.md")}
        (self.tmp / "docs").mkdir()
        self.every("read-guard.py", True, ["cat $UML_STATE/*/other-1.md", "cat $UML_STATE/rep*/other-1.md", f"cd {s} && cat */*.md", f"cd {s} && rg x", f"cp -r {s} /tmp/x", f"find {s} -name '*.md' -exec cat {{}} +",
                                           f"find {s} -name '*.md' | xargs cat", "cat ${UML_STATE:-x}/reports/other-1.md", f"grep -r x {s}/*", f"grep -rn x docs {s}/reports", f"rg -e x {s}"], **kw)
        self.every("read-guard.py", False, ["grep -n '/' docs/a.md", "grep -c / docs/a.md", "rg '/' src", "grep -rn '~/' docs", f"echo '{s}/reports/other-1.md was not read' >> $UML_REPORT", "mkdir -p $UML_STATE/reports && echo x > $UML_REPORT",
                                            "find docs -name '*.md' -exec cat {} +", "cat docs/*.md", "grep -A 3 '/' docs/a.md"], cwd=self.tmp / "docs", **kw)
        self.hook = "read-guard.py"
        self.assertTrue(self.call({"tool_name": "Grep", "tool_input": {"pattern": "x"}, "cwd": str(s)}, "research", UML_RUN="me-1"))

    def test_the_agents_own_copy_inside_the_state_folder(self):
        copy = self.state / "copies/me-1"
        (copy / "docs").mkdir(parents=True)
        self.every("read-guard.py", False, ["cat docs/a", "git status", "rg x"], role="research", cwd=copy, UML_HUB=str(copy))

    def test_a_folder_reached_by_a_relative_step(self):
        up = f"../{self.state.name}"
        (self.tmp / "docs").mkdir(exist_ok=True)
        kw = {"role": "research", "UML_REPORT": str(self.state / "reports/me-1.md")}
        self.every("read-guard.py", True, [f"cd {up}/reports && cat other-1.md", f"cd {up}/reports && cat *", f"cd {up} && grep -rn x .", f"cd {up} && rg x", f"cd {up}/reports && ls"], cwd=self.tmp / "docs", **kw)
        self.every("read-guard.py", False, ["cd ../docs && cat a.md && ls", "cp -r . ~", f"cd {up} && ls"], cwd=self.tmp / "docs", **kw)

    def test_quotes_with_escapes_and_other_ways_to_feed_a_program(self):
        push, py = "git push --force origin main", "import os; os.system('git push --force origin main')"
        self.every("git-guard.py", True, [f"git commit -m $'it\\'s done' && {push}", f"echo $'it\\'s' <<E\nq\nE\n{push}", f"cat <<E | tee f | sh\n{push}\nE", f"cat <<E | sed 's/|/x/' | bash\n{push}\nE", f"<<E bash\n{push}\nE",
                                          f"<<E python3 -\n{py}\nE", f"uv run python - <<E\n{py}\nE", f"uv run -- {push}", f"uv run --with x --python 3.12 {push}", f"uv run -q {push}", f"poetry run -- {push}", f"cat <<E\n$({push})\nE"])
        self.every("git-guard.py", False, [f"cat <<'E'\n$({push})\nE", f"cat <<E\n\\$({push}) \\`{push}\\`\nE", f"cat <<E | tee f | wc -l\n{push}\nE", f"echo $'it\\'s; {push}'", f"cat <<E | sed 's| sh |x|'\n{push}\nE"])

    def test_found_files_are_taken_away(self):
        self.every("dispatch-guard.py", True, ["find $UML_STATE/runs -name '*.json' -exec rm {} +", "find $UML_STATE/runs -type f | xargs rm -f", "ls $UML_STATE/runs/*.json | xargs rm"])
        self.every("dispatch-guard.py", False, ["find $UML_STATE/runs -name '*.json' -exec cat {} +", "find $UML_STATE/songs -name '*.md' -exec rm {} +", "ls $UML_STATE/runs | xargs -n1 echo", "ls $UML_STATE/runs | head; find . -name '*.tmp' | xargs rm", "find build -type f | xargs rm"])


if __name__ == "__main__":
    unittest.main()
