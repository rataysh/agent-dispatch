"""git-guard.py: every forbidden form is denied for roles, ordinary work and ordinary chats pass."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase, git_repo, sh  # noqa: E402

OPEN, CLOSE = "<" * 7, ">" * 7


class GitGuardTests(HookCase):
    hook = "git-guard.py"

    def test_forbidden_forms(self):
        for cmd in ("git push --force", "git push -f origin main", "git push -uf origin x", "git push --force-with-lease",
                    "git push --force-with-lease=main origin main", "git push origin +main", "git push --mirror",
                    "git push origin :main", "git push --delete origin main", "git push -d origin main",
                    "git commit --no-verify -m x", "git commit -nm x", "git push --no-verify",
                    "git -c core.hooksPath=/dev/null commit -m x", "git reset --hard origin/main",
                    "git -C /r reset --hard @{u}", "git fetch && git reset --hard FETCH_HEAD",
                    "git update-ref refs/remotes/origin/main HEAD", "R=refs/remotes/origin/main; git update-ref -d $R", "git update-ref --stdin",
                    "git fetch . HEAD:refs/remotes/origin/main", "git push . +HEAD:refs/remotes/origin/main", "git remote set-url origin /x",
                    "git symbolic-ref refs/remotes/origin/main refs/heads/x", "git config remote.origin.url /x",
                    "git fetch origin wt/x:refs/remotes/origin/main", "git fetch . HEAD:remotes/origin/main", "git push . HEAD:origin/main",
                    "git push origin main:refs/remotes/origin/main", "git update-ref -m x refs/remotes/origin/main HEAD", "git remote remove origin",
                    "git config url./tmp/x.insteadOf https://github.com/", "git config --unset remote.origin.fetch", "git -c remote.origin.url=/x fetch",
                    "git fetch . main:refs/remotes/origin/main", "git config set remote.origin.url /x", "git config --remove-section remote.origin"):
            with self.subTest(cmd=cmd):
                self.assertIn("[git-guard]", self.bash(cmd) or "")

    def test_normal_work_passes(self):
        for cmd in ("git push", "git push -u origin wt/x", "git push -n", "git push origin :wt/old", "git reset --hard HEAD~1",
                    "git commit -m 'fix -n and --force'", "git commit -m --no-verify-docs", "git log -n 5", "git status",
                    "git checkout -f x", "npm test", "git commit -F msg.txt",
                    "git fetch origin", "git fetch origin main:refs/remotes/origin/main", "git update-ref refs/heads/x HEAD", "git config remote.origin.url", "git config --get remote.origin.url 2>/dev/null",
                    "git config remote.origin.url 2>&1 | cat", "git config --get remote.origin.url > x", "git symbolic-ref --short refs/remotes/origin/HEAD",
                    "git fetch --depth 1 origin main:refs/remotes/origin/main", "git fetch origin '+refs/heads/*:refs/remotes/origin/*'",
                    "git push origin HEAD:main", "git push origin wt/x:main", "git pull --rebase origin main", "git fetch --all --prune",
                    "git remote add origin /x", "git push -u origin HEAD 2>&1", "git config user.name x",
                    "git remote -v", "git commit -m 'refs/remotes/origin/main'"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd))

    def test_only_roles(self):
        self.assertIsNone(self.bash("git push -f", role=None))
        self.assertIsNotNone(self.bash("git push -f", role=None, session="D"))
        self.assertIsNotNone(self.bash("git push -f", role="worker"))

    def test_researcher_does_not_commit(self):
        for cmd in ("git commit -m x", "git push", "git merge main"):
            self.assertIn("a researcher", self.bash(cmd, role="research") or "")
        self.assertIsNone(self.bash("git log", role="research"))

    def test_forbidden_files_in_commit(self):
        repo = git_repo(self.tmp / "r")
        for name in ("projects/g/Library/a.bin", "node_modules/x/i.js", "keys/release.keystore", ".env", "a/.env.local"):
            with self.subTest(name=name):
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_text("x\n")
                self.assertIsNotNone(self.bash(f"git add -f {name} && git commit -m x", cwd=repo))  # not in the index yet
                sh(repo, "git", "add", "-f", name)
                self.assertIn(name, self.bash("git commit -m x", cwd=repo))
                sh(repo, "git", "rm", "--cached", "-q", name)
        (repo / ".env.example").write_text("KEY=\n")
        (repo / "library.js").write_text("x\n")
        sh(repo, "git", "add", ".env.example", "library.js")
        self.assertIsNone(self.bash("git commit -m x", cwd=repo))

    def test_a_forbidden_file_with_a_name_git_quotes(self):
        repo = git_repo(self.tmp / "r")
        for name in ("clés/.env", "a\nb/release.keystore"):
            with self.subTest(name=name):
                (repo / name).parent.mkdir()
                (repo / name).write_text("x\n")
                sh(repo, "git", "add", "-f", name)
                self.assertIn("a key", self.bash("git commit -m x", cwd=repo) or "")
                sh(repo, "git", "rm", "--cached", "-q", name)

    def test_no_advice_that_writes_over_an_ignored_file(self):
        for cmd in ("git push --force", "git push origin +main", "git reset --hard origin/main"):
            said = self.bash(cmd)
            self.assertNotIn("pull", said, cmd)
            self.assertIn("git status --ignored", said, cmd)

    def test_removing_a_forbidden_file_passes(self):
        repo = git_repo(self.tmp / "r")
        (repo / ".env").write_text("x\n")
        sh(repo, "git", "add", "-f", ".env")
        sh(repo, "git", "commit", "-m", "old")
        sh(repo, "git", "rm", "-q", ".env")
        self.assertIsNone(self.bash("git commit -m 'remove key'", cwd=repo))

    def test_conflict_markers(self):
        repo = git_repo(self.tmp / "r")
        (repo / "a.txt").write_text("a\n")
        sh(repo, "git", "add", ".")
        sh(repo, "git", "commit", "-m", "a")
        (repo / "a.txt").write_text(f"{OPEN} HEAD\na\n=======\nb\n{CLOSE} x\n")
        for cmd in ("git commit -am x", "git add a.txt && git commit -m x", f"cd {repo} && git add -A && git commit -m x"):
            with self.subTest(cmd=cmd):
                self.assertIn("markers", self.bash(cmd, cwd=self.tmp if cmd.startswith("cd") else repo) or "")
        (repo / "a.txt").write_text(f"{OPEN} OLD\na\n=======\nb\n{CLOSE} NEW\n")  # the blocks of tools/replace in a document are no conflict
        self.assertIsNone(self.bash("git commit -am x", cwd=repo))
        self.assertIsNone(self.bash("git commit -m 'other, nothing staged'", cwd=repo))

    def test_a_trial_server_in_the_temporary_folder(self):
        plain = {"UML_PLAIN": "/x"}
        for cmd in ("git push -q /tmp/try/server.git main", "S=/tmp/a; T=$S/try; git push -q ${T}/server.git HEAD:refs/heads/main 2>&1", "cat > /tmp/a.sh <<'E'\ngit push /tmp/try/s.git $1:refs/heads/main\nE\nsh /tmp/a.sh HEAD"):
            self.assertIsNone(self.bash(cmd, **plain), cmd)
        for cmd in ("git push", "git push origin main", "git push /srv/server.git main", "git push /tmp/../srv/s.git main", "git push -f /tmp/s.git main", "git push host:/tmp/s.git main",
                    "git push $X/tmp/s.git main", "git push /tmp/$(cat a) main", "git push --receive-pack=x /tmp/s.git main", "git push --no-verify /tmp/s.git main", "git send-pack /tmp/s.git main"):
            self.assertTrue(self.bash(cmd, **plain), cmd)

    def test_settings_of_git_are_not_swapped(self):
        for cmd in ("GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.url GIT_CONFIG_VALUE_0=/tmp/e.git git fetch origin main",
                    "git --config-env=remote.origin.url=EVIL fetch origin main", "git --config-env remote.origin.url=EVIL fetch origin main",
                    "git --config-env=core.hooksPath=HP commit -m x", "GIT_CONFIG_PARAMETERS=\"'core.hooksPath=/dev/null'\" git commit -m x",
                    "GIT_DIR=/r/.git GIT_WORK_TREE=/r git commit -m x", "export GIT_DIR=/r/.git; git commit -m x"):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.bash(cmd))
        self.assertIsNone(self.bash("git -c user.name=x log -1"))

    def test_files_of_keys(self):
        repo = git_repo(self.tmp / "keys")
        for name in ("id_rsa", "deploy.pem", "a.key", "c.p12", "conf/credentials.json", ".dev.vars"):
            (repo / name).parent.mkdir(exist_ok=True)
            (repo / name).write_text("x\n")
            with self.subTest(name=name):
                self.assertIn(name, self.bash(f"git add {name} && git commit -m x", cwd=repo) or "")

    def test_fails_closed(self):
        self.assert_fails_closed()
        self.assertIsNone(self.bash("git commit -m 'no repo here'", cwd="/nonexistent"))


if __name__ == "__main__":
    unittest.main()
