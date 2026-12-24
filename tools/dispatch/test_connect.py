"""`dispatch connect` and what follows from it: keys in the address, a repository of the person's own, a person with Codex only, the switch."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import connect  # noqa: E402
import dispatch_core as core  # noqa: E402
import engine  # noqa: E402
import installed  # noqa: E402
import trust  # noqa: E402


class TestConnect(installed.Installed):
    def table_now(self) -> dict:
        return json.loads((self.mine / "repos.json").read_text())

    def traces(self, word: str) -> list[str]:
        """Files of the state, the copies and the personal folder with the word, and the engine's whole history."""
        found = [str(p) for part in ("state", "mine", "copies") for p in (self.root / part).rglob("*") if p.is_file() and word.encode() in p.read_bytes()]
        return found + [x for x in self.sh.git(self.engine, "log", "--all", "-p", "--format=%H")[1].splitlines() if word in x]

    def test_a_key_in_the_address_is_written_nowhere(self):
        self.sh.git(self.toys, "config", "remote.origin.url", "https://user:FAKE@server.example/site")
        for own in (False, True):
            with self.assertRaisesRegex(connect.Refused, "holds a password") as said:
                self.connect(self.toys, own=own)
            self.assertNotIn("FAKE", str(said.exception))
        (self.mine / "repos.json").write_text(json.dumps({"repos": {"toys": {"url": "https://FAKE@server.example/site"}}}))
        with self.assertRaisesRegex(engine.Refused, "holds a password") as said:
            engine.sync(self.engine)
        self.assertNotIn("FAKE", str(said.exception))
        self.assertEqual(self.traces("FAKE"), [str(self.mine / "repos.json")], "only where the person wrote it")

    def test_another_address_for_sending_is_refused_at_once(self):
        """`start` would refuse it anyway, after the person has filled in the card."""
        was = (self.mine / "repos.json").read_text()
        for key, value in (("pushurl", "https://user:FAKE@server.example/site"), ("pushurl", "https://server.example/other"), ("url", "https://FAKE@server.example/two")):
            self.sh.git(self.toys, "config", "--add", f"remote.origin.{key}", value)
            for own in (False, True):
                with self.subTest(key=key, value=value, own=own), self.assertRaisesRegex(connect.Refused, "one more address|holds a password") as said:
                    self.connect(self.toys, own=own)
                self.assertNotIn("FAKE", str(said.exception))
                self.assertNotIn("server.example", str(said.exception))
            self.sh.git(self.toys, "config", "--unset", f"remote.origin.{key}", value.replace(".", "[.]"))
        self.assertEqual((self.mine / "repos.json").read_text(), was)
        self.assertEqual(self.traces("FAKE"), [])
        self.connect(self.toys / "game", checks="none")

    def test_a_parameter_of_any_name_is_not_printed(self):
        for tail in ("?access=FAKE", "?token=FAKE", "?whatever=FAKE", "#FAKE", ";v=FAKE"):
            self.sh.git(self.toys, "config", "remote.origin.url", f"https://server.example/site{tail}")
            p = self.dispatch("connect", self.toys)
            self.assertEqual((p.returncode, p.stdout), (1, ""), tail)
            self.assertIn("holds a password", p.stderr)
            self.assertNotIn("FAKE", p.stderr)
        self.assertEqual(self.traces("FAKE"), [])

    def test_a_parameter_that_came_later_is_not_shown(self):
        self.connect(self.toys / "game", checks="none")
        self.sh.git(self.toys, "config", "remote.origin.url", "https://server.example/site?access=FAKE")
        p = self.dispatch("start", "--project", "game", "--title", "t", "--task-file", self.task)
        self.assertIn("origin goes to", p.stderr)
        self.assertNotIn("FAKE", p.stderr)

    def test_a_check_command_comes_back_as_it_was_typed(self):
        notes = self.folder()
        for n, command in enumerate(('python3 -c "print(1)"', 'echo "a # b"', 'test "a\\b" = \'a\\b\'', "echo 'x' # y", 'printf "\\n"', '"./my tests"')):
            self.connect(notes, name=f"n{n}", checks=command)
            card = core.load_card(self.mine, f"n{n}")
            self.assertEqual(card["checks"], command)
        with self.assertRaisesRegex(connect.Refused, "one line"):
            self.connect(notes, name="two", checks="a\nb")
        run = self.start("n0")
        self.assertIn("passed", core.cmd_merge(self.sh, self.paths, run["run_id"]))

    def test_one_repository_is_connected_in_one_way(self):
        self.connect(self.toys / "game", checks="none")
        was = (self.mine / "repos.json").read_text()
        with self.assertRaisesRegex(connect.Refused, "already connected as a repository we are a guest in"):
            self.connect(self.toys / "other", own=True)
        self.assertEqual((self.mine / "repos.json").read_text(), was)
        self.connect(self.toys / "other", checks="none")
        (self.mine / "repos.json").write_text("{}")
        self.connect(self.toys / "game", own=True)
        with self.assertRaisesRegex(connect.Refused, "straight into its main branch"):
            self.connect(self.toys / "other")

    def test_the_dispatcher_writes_nothing_into_a_guests_repository(self):
        self.connect(self.toys / "game", checks="none")
        core.write_dispatcher(self.paths, "S")
        env = {"UML_HUB": str(self.engine)}
        ours = lambda path: self.hook("edit-guard", "Write", {"file_path": str(path)}, self.root, env)  # noqa: E731
        for rel in ("game/PROJECT.md", "game/docs/backlog.md", "PROJECT.md"):
            self.assertIn("do not edit", ours(self.toys / rel) or "", rel)
        self.assertIsNone(ours(self.mine / "projects/game/PROJECT.md"))
        table = self.table_now()
        table["repos"]["toys"] = {k: v for k, v in table["repos"]["toys"].items() if k in ("url", "clone")}
        (self.mine / "repos.json").write_text(json.dumps(table))
        engine.sync(self.engine)
        self.assertIsNone(ours(self.toys / "game/PROJECT.md"), "in a repository of the person's own the card is the dispatcher's work")

    def test_a_key_that_came_later_is_not_shown(self):
        self.connect(self.toys / "game", checks="none")
        self.sh.git(self.toys, "config", "remote.origin.url", "https://user:FAKE@server.example/site")
        with self.assertRaisesRegex(core.DispatchError, "origin goes to") as said:
            self.start()
        self.assertNotIn("FAKE", str(said.exception))
        self.assertEqual(self.traces("FAKE"), [])

    def test_an_own_repository_does_not_live_by_our_tidiness(self):
        said = "\n".join(self.connect(self.toys / "game", own=True))
        self.assertIn("game/PROJECT.md", said)
        self.assertNotIn("NOT there", said)
        self.assertIs(self.table_now()["repos"]["toys"]["hygiene"], False)
        long = {"game/big.py": "x = 1\n" * 305}
        run = self.start()
        self.commit(run, long, "Add big")
        self.assertRegex(core.cmd_merge(self.sh, self.paths, run["run_id"]), "^[0-9a-f]{10}")
        table = self.table_now()
        del table["repos"]["toys"]["hygiene"]  # a list from before: nothing is loosened by an update
        (self.mine / "repos.json").write_text(json.dumps(table))
        engine.sync(self.engine)
        run = self.start()
        self.commit(run, {"game/big2.py": "x = 1\n" * 305}, "Add big2")
        with self.assertRaisesRegex(core.DispatchError, "repo-hygiene found errors"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_a_secret_still_stops_an_own_repository(self):
        self.connect(self.toys / "game", own=True)
        run = self.start()
        self.commit(run, {"game/k.pem": "-----BEGIN " + "PRIVATE KEY-----\n"}, "Add k")
        with self.assertRaisesRegex(core.DispatchError, "looks like a secret"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_own_says_what_it_needs(self):
        was = (self.mine / "repos.json").read_text()
        with self.assertRaisesRegex(connect.Refused, "--checks does not go"):
            self.connect(self.toys / "game", own=True, checks="pytest")
        self.assertEqual((self.mine / "repos.json").read_text(), was)
        self.assertIn("NOT there yet", "\n".join(self.connect(self.lib, own=True)))

    def test_git_without_a_server_is_named_so(self):
        notes = self.folder()
        self.sh.git(notes, "init", "-q")
        self.sh.git(notes, "remote", "add", "elsewhere", "https://server.example/x")
        self.assertIn("git without a remote named origin", "\n".join(self.connect(notes, checks="none")))

    def test_a_repository_in_a_folder_called_hub(self):
        there = self.root / "work/hub"
        self.sh.git(self.root, "clone", "-q", str(self.root / "toys.git"), str(there))
        self.connect(there, name="my-hub", checks="none")
        self.assertEqual((list(self.table_now()["repos"]), self.table_now()["projects"]["my-hub"]["repo"]), (["my-hub"], "my-hub"))
        with self.assertRaisesRegex(connect.Refused, "--name"):
            self.connect(there, checks="none")

    def test_codex_alone(self):
        self.trust()
        notes, nowhere = self.folder("my notes"), lambda name: None
        self.trust()
        only = lambda name: "/bin/codex" if name == "codex" else None  # noqa: E731
        for n, (env, which) in enumerate((({"CODEX_SESSION_ID": "s"}, nowhere), ({"CODEX_THREAD_ID": "t"}, nowhere), ({}, only))):
            with self.subTest(env=env), mock.patch.dict(os.environ, {**env, "CODEX_HOME": str(self.root / "codex")}), mock.patch.object(trust.shutil, "which", which):
                (self.mine / "repos.json").write_text("{}")
                said = self.connect(self.toys / "game", name=f"g{n}", checks="none")
                self.assertRegex(said[-1], r"for Codex agents.*toys && codex`")
                self.assertEqual(self.table_now()["repos"]["toys"]["agents"], ["claude", "codex"])
                self.assertIn(f"cd '{notes}' && codex`", self.connect(notes, name=f"n{n}", checks="none")[-1])
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "c"}):
            self.assertRegex(self.connect(notes, name="last", checks="none")[-1], "for Claude agents.*&& claude`")

    def test_a_trusted_folder_above_is_enough_for_claude(self):
        """Claude Code asks nothing inside a trusted folder and writes no record there: the advice "open it once, answer yes" could never be fulfilled."""
        home, config = self.root / "person", self.root / "claude-config"
        site = home / "Documents/My Site"
        site.mkdir(parents=True)
        config.mkdir()
        for trusted, ok in ((site, True), (home / "Documents", True), (home, False), (home / "Documents/My", False), (None, False)):
            (config / ".claude.json").write_text(json.dumps({"projects": {str(site): {"hasTrustDialogAccepted": False}, **({str(trusted): {"hasTrustDialogAccepted": True}} if trusted else {})}}))
            with self.subTest(trusted=trusted), mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config), "HOME": str(home)}):
                self.assertEqual(trust.missing(site) == "", ok)

    def test_an_old_git_is_named_before_the_work_not_at_its_merge(self):
        real = connect.out
        with mock.patch.object(connect, "out", lambda folder, *a: "git version 2.39.5 (Apple Git-154)" if a == ("--version",) else real(folder, *a)):
            with self.assertRaisesRegex(connect.Refused, "git 2.41 or newer"):
                self.connect(self.toys / "game", checks="none")
            self.connect(self.folder(), name="plain", checks="none")  # an ordinary folder has no merge

    def test_a_command_to_copy_survives_a_space_in_the_folder(self):
        there = self.root / "work/My Site"
        self.sh.git(self.root, "clone", "-q", str(self.root / "toys.git"), str(there))
        with mock.patch.object(connect, "out", return_value=""), self.assertRaisesRegex(connect.Refused, "git -C '.*/My Site' remote set-head"):
            connect.trunk(there)
        with self.assertRaisesRegex(connect.repos.Broken, "git clone https://server.example/x '.*/No Such'"):
            connect.repos.require_clone(self.root / "No Such", "https://server.example/x", "x")

    def test_off_connects_nothing(self):
        self.dispatch("off")
        with self.assertRaisesRegex(connect.Refused, "switched off"):
            self.connect(self.toys / "game", checks="none")

    def test_off_during_the_checks_stops_the_push(self):
        off = self.paths.state / "off"
        self.connect(self.toys / "game", own=True)
        run = self.start()
        self.commit(run, {"game/a.js": "1\n"}, "Add a")
        with mock.patch.object(core, "run_checks", lambda *a: off.write_text("")), self.assertRaisesRegex(core.DispatchError, "switched off"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual(self.log("toys"), ["init"])
        off.unlink()
        notes = self.folder()
        self.connect(notes, checks=f"touch '{off}'")
        run = self.start("notes")
        with self.assertRaisesRegex(core.DispatchError, "switched off"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual(core.load_run(self.paths, run["run_id"])["state"], "running")

    def test_the_dispatcher_does_not_edit_an_ordinary_folder(self):
        notes = self.folder()
        self.connect(notes, checks="none")
        core.write_dispatcher(self.paths, "S")
        env = {"UML_HUB": str(self.engine)}
        for tool in ("Edit", "Write"):
            self.assertIn("do not edit folders/notes/deep/b.txt", self.hook("edit-guard", tool, {"file_path": str(notes / "deep/b.txt")}, self.root, env) or "")
        for path in (self.mine / "projects/notes/PROJECT.md", self.mine / "docs/backlog.md", self.root / "notes-2/a.txt"):
            self.assertIsNone(self.hook("edit-guard", "Write", {"file_path": str(path)}, self.root, env), path)
        for line in (f"echo x > '{notes}/a.txt'", f"cd '{notes}' && sed -i '' s/a/b/ a.txt", f"N={notes}; rm -rf $N/deep", f"sh -c 'cp /etc/hosts {notes}/deep/'",
                     f"cat <<X >> {notes}/a.txt\nhello\nX", f"mv {notes}/a.txt /tmp/", f"rm -rf {notes}", f"rm -rf {notes.parent}", f"mv {notes} /tmp/x", f"cp /etc/hosts {notes}",
                     f"cp -t {notes} /etc/hosts", f"sed -Ei s/a/b/ {notes}/a.txt", f"cd {notes} && echo x>a.txt", f"cd {notes} && > a.txt", f"cd {notes} && sed -i '' -e s/a/b/ a.txt", f"dd if=/etc/hosts of={notes}/a.txt", f"chmod -w {notes}/a.txt", f"chmod -R -x {notes}",
                     f"rm -rf {notes.parent}/*", f"rm -rf {notes}*", f"mv -t /tmp {notes.parent}", f"sh -c 'echo x' > {notes}/a.txt", f"echo x >| {notes}/a.txt", f"rsync -a /tmp/x/ {notes}/"):
            self.assertIn("do not edit folders/notes/", self.hook("edit-guard", "Bash", {"command": line}, self.root, env) or "", line)
        for line in (f"cat '{notes}/a.txt' > /dev/null 2>&1", f"cp {notes}/a.txt {self.root}/out.txt", f"echo '> {notes}/a.txt'", f"git -C {notes} status", f"echo x >> {self.mine}/rules.md", f"cd {notes} && ls 2>&1", f"cd {notes} && ls >/dev/null 2>&1",
                     f"cd {notes} && git status >&2", f"grep '>' {notes}/a.txt", f"cd {notes} && grep -c 'a>b' a.txt", f"cd {notes} && dd if=a.txt of=/tmp/b", f"cd {notes} && chmod +x /tmp/x",
                     f"cd {notes} && sed -i '' s/a/b/ /tmp/x", f"cd {notes} && sed -n -e 1p a.txt", f"mv /tmp/a {notes.parent}/", f"cd {notes} && ls 2>&-", f"rsync -avt {notes}/ /tmp/x",
                     f"cp -t /tmp {notes}/a.txt", f"touch -r {notes}/a.txt /tmp/x", "rm -rf /tmp/other/*", f"cat {notes}/a.txt | sh -c 'wc -l' > /tmp/n"):
            self.assertIsNone(self.hook("edit-guard", "Bash", {"command": line}, self.root, env), line)
        core.write_dispatcher(self.paths, "another")
        self.assertIsNone(self.hook("edit-guard", "Edit", {"file_path": str(notes / "a.txt")}, self.root, env))
        self.assertIsNone(self.hook("edit-guard", "Bash", {"command": f"rm {notes}/a.txt"}, self.root, env))


if __name__ == "__main__":
    unittest.main()
