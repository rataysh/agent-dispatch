"""git-behind-guard.py on real temporary repositories: someone's commits on the upstream stop a commit, the rest does not."""
import subprocess
import unittest

from hook_testkit import HookCase, git_repo, sh


class GitBehindGuardTests(HookCase):
    hook = "git-behind-guard.py"

    def setUp(self):
        super().setUp()
        self.origin = self.tmp / "origin.git"
        sh(self.tmp, "git", "init", "--bare", "-b", "main", str(self.origin))
        self.mine = git_repo(self.tmp / "my copy")
        self.commit(self.mine, "start")
        sh(self.mine, "git", "remote", "add", "origin", str(self.origin))
        sh(self.mine, "git", "push", "-u", "origin", "main")
        self.other = self.tmp / "other"
        sh(self.tmp, "git", "clone", str(self.origin), str(self.other))
        git_repo(self.other)

    def commit(self, repo, name, text="x\n"):
        (repo / name).write_text(text)
        sh(repo, "git", "add", "-A")
        sh(repo, "git", "commit", "-m", name)

    def someone_pushes(self, name="theirs", branch="main", text="x\n"):
        self.commit(self.other, name, text)
        sh(self.other, "git", "push", "origin", f"HEAD:{branch}")

    def ask(self, cmd="git commit -m x", cwd=None):
        return self.bash(cmd, None, cwd=cwd or self.mine)

    def test_level_and_ahead_pass(self):
        self.assertIsNone(self.ask())
        self.commit(self.mine, "more")
        self.assertIsNone(self.ask())

    def test_every_spelling_of_a_commit_is_stopped(self):
        self.someone_pushes()
        for cmd in ("git commit -m x", "git commit --amend", "git add -A && git commit -m x", "X=1 git commit", "command git commit", "/usr/bin/git commit",
                    "bash -c 'git commit -m x'", "if true; then git commit -m x; fi", "{ git commit -m x; }", "(git commit)", "a=$(git commit)",
                    "git \\\n commit -m x", "git --no-pager -c a=b commit", "git status\ngit commit", "git commit -m \"$(cat <<'EOF'\nfix: don't\nEOF\n)\"",
                    "git pull --rebase; git commit -m x", "git pull --rebase || git commit -m x", "git pull origin other && git commit -m x",
                    "git fetch && git commit -m x", "echo git pull && git commit -m x", "git pull --rebase && git add commit.txt; git commit -m x",
                    "git pull | tail -1 && git commit -m x", "git pull && git switch main && git commit -m x", "git -C ../other pull && git commit -m x",
                    "cd ../other && git pull && git commit -m a; cd '../my copy'; git commit -m x", "cat <<<ok\ngit commit -m x",
                    "cd ~nosuch || git commit -m x", "cd ~- ; git commit -m x", "cd ../other; cd -; git commit -m x", "git commit -m --dry-run",
                    "git commit -am --dry-run", "git commit -m x -- --dry-run",
                    "npx -c 'git commit -m x'", "npm exec -- git commit -m x", "find . -exec git pull \\; && git commit -m x"):
            with self.subTest(cmd=cmd):
                self.assertIn("main is 1 commit(s) behind origin/main", self.ask(cmd) or "")

    def test_the_repository_of_the_commit_is_checked(self):
        self.someone_pushes()
        for cmd in ("cd 'my copy' && git commit -m x", "git -C 'my copy' commit -m x", "git --no-pager -C 'my copy' commit",
                    "D='my copy'; git -C \"$D\" commit -m x", "git --git-dir 'my copy/.git' --work-tree='my copy' commit",
                    "cd other && git commit -m x; cd '../my copy' && git commit -m x"):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.ask(cmd, cwd=self.tmp))
        self.assertIsNone(self.ask(f"cd '{self.other}' && git commit -m x"))

    def test_not_a_commit(self):
        self.someone_pushes()
        for cmd in ("git status", "git log commit", "git --no-pager log commit", "echo git commit", "echo 'x; git commit'", "# git commit", "git commit-tree x",
                    "git commit --dry-run", "cat > a <<'EOF'\ngit commit\nEOF", "git push", "ls"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.ask(cmd))

    def test_catching_up_in_the_same_line_passes(self):
        self.someone_pushes()
        for cmd in ("git pull --rebase && git commit -m x", "git pull --rebase && npx -c 'git commit -m x'", "git pull --rebase --autostash && git add -A && git commit -m x",
                    "git pull --rebase &&\ngit commit -m x", "mkdir -p s; git pull --rebase && cd s && git commit -m x",
                    "git pull --rebase > /dev/null && git commit -m x", "git status; git pull --rebase 2>&1 && git commit -m \"$(cat <<'EOF'\nfix\nEOF\n)\"; git log"):
            (self.mine / "s").mkdir(exist_ok=True)
            self.assertIsNone(self.ask(cmd), cmd)

    def test_merge_that_brings_the_upstream_can_be_finished(self):
        self.commit(self.mine, "same", "mine\n")
        self.someone_pushes("same", text="theirs\n")
        self.assertIsNotNone(self.ask())
        sh(self.mine, "git", "fetch")
        subprocess.run(["git", "merge", "origin/main"], cwd=self.mine, capture_output=True)
        self.assertTrue((self.mine / ".git/MERGE_HEAD").exists())
        self.assertIsNone(self.ask())
        self.someone_pushes("later")
        self.assertIsNotNone(self.ask())

    def test_own_commits_left_by_a_rebase_are_not_a_lag(self):
        sh(self.mine, "git", "switch", "-c", "work")
        self.commit(self.mine, "a")
        sh(self.mine, "git", "push", "-u", "origin", "work")
        self.someone_pushes()
        sh(self.mine, "git", "fetch")
        sh(self.mine, "git", "rebase", "origin/main")
        self.assertIsNone(self.ask())
        sh(self.other, "git", "fetch")
        sh(self.other, "git", "checkout", "-B", "work", "origin/work")
        self.someone_pushes("b", "work")
        self.assertIn("work is 1 commit(s) behind origin/work", self.ask())

    def test_nothing_to_compare_with_passes(self):
        self.someone_pushes()
        sh(self.mine, "git", "checkout", "--detach")
        self.assertIsNone(self.ask())
        sh(self.mine, "git", "switch", "-c", "local")
        self.assertIsNone(self.ask())
        self.assertIsNone(self.ask(cwd=self.tmp))
        sh(self.mine, "git", "switch", "main")
        sh(self.mine, "git", "remote", "set-url", "origin", str(self.tmp / "gone"))
        self.assertIsNone(self.ask())

    def test_advice_works_with_uncommitted_changes(self):
        self.someone_pushes()
        (self.mine / "start").write_text("changed\n")
        advice = self.ask().split("repeat the commit: ")[1]
        subprocess.run(advice, shell=True, check=True, capture_output=True, cwd=self.tmp)
        self.assertIsNone(self.ask())
        self.assertEqual((self.mine / "start").read_text(), "changed\n")

    def test_advice_never_costs_an_ignored_file(self):
        (self.mine / ".git/info/exclude").write_text("*.local*\n")
        names = ("config.local", "odd.local\n")
        for name in names:
            (self.mine / name).write_text("the only copy\n")
            (self.other / name).write_text("from the server\n")
        self.someone_pushes()
        self.commit(self.mine, "mine")  # both sides have commits: git merge --no-overwrite-ignore would not help
        said = self.ask()
        self.assertIn("move away config.local, 'odd.local\\n'", said)
        self.assertNotRegex(said, "rebase|pull|autostash")
        kept = self.tmp / "kept"
        kept.mkdir()
        for name in names:
            (self.mine / name).rename(kept / name)
        said = self.ask()
        (self.mine / "config.local").write_text("the only copy\n")  # the advice is for what the server has now, not later
        (self.mine / "config.local").unlink()
        self.commit(self.other, "later.local.txt", "from the server\n")
        sh(self.other, "git", "push", "origin", "HEAD:main")
        (self.mine / "later.local.txt").write_text("the only copy\n")
        subprocess.run(said.split("repeat the commit: ")[1], shell=True, check=True, capture_output=True, cwd=self.tmp)
        self.assertEqual((self.mine / "later.local.txt").read_text(), "the only copy\n")
        self.assertEqual((self.mine / "config.local").read_text(), "from the server\n")

    def test_no_command_when_it_is_not_known_what_is_in_the_way(self):
        self.someone_pushes()
        said = self.ask("git --git-dir 'my copy/.git' --work-tree='my copy' commit", cwd=self.tmp)
        self.assertIn("git status --ignored", said)
        self.assertNotRegex(said, "rebase|pull")

    def test_strange_input_passes(self):
        self.assert_fails_closed()


if __name__ == "__main__":
    unittest.main()
