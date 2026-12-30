"""A helper updates the plugin by itself. `claude` is a small script: a catalogue, what is installed; everything after it is real, the restart of the process too."""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import assist  # noqa: E402
import dispatch_core as core  # noqa: E402
import engine  # noqa: E402
import errands  # noqa: E402
import foreign  # noqa: E402
import installed  # noqa: E402
import machines  # noqa: E402
import renew  # noqa: E402
import workshop  # noqa: E402

CLAUDE = '''#!/usr/bin/env python3
import json, pathlib, sys
at = pathlib.Path(__file__).resolve().parent.parent / "claude.json"
d, a = json.loads(at.read_text()), sys.argv[1:]
d["asked"].append(" ".join(a))
if a[:2] == ["plugin", "list"]:
    print(json.dumps(d["installed"]))
elif a[:2] == ["plugin", "update"]:
    if d.get("broken") or a[-1] in d.get("stale", []):
        print(json.dumps({"outcome": "failed", "message": "no network"}))
        at.write_text(json.dumps(d))
        sys.exit(1)
    for p in d["installed"]:
        p.update(d["newest"])
at.write_text(json.dumps(d))
'''
MAIN = '''import json, sys
for line in sys.stdin:
    said = json.loads(line)
    print(json.dumps({"v": 1, "version": "0.2.0", "heard": list(said.get("results") or {}), "orders": []}), flush=True)
'''


class Updating(installed.Installed):
    def setUp(self):
        super().setUp()
        self.new = self.version("0.2.0", {"core/tools/dispatch/errands.py": (HERE / "errands.py").read_text() + "# newer\n"})
        foreign.write(self.root, {"bin/claude": CLAUDE, "main.py": MAIN})
        (self.root / "bin/claude").chmod(0o755)
        os.environ.update(PATH=f"{self.root / 'bin'}:{os.environ['PATH']}", UML_LINK=json.dumps([sys.executable, str(self.root / "main.py")]), CLAUDE_CONFIG_DIR=str(self.root / "claude"))
        self.claude(installed=[{"id": f"{workshop.BASE}@some-shop", "version": "0.1.0", "scope": "user", "installPath": str(self.source.parent)}],
                    newest={"version": "0.2.0", "installPath": str(self.new.parent)}, asked=[])
        core.write_json(self.paths.state / "helper.json", {"name": "book", "to": ["me@main"], "key": "/none", "since": 1})

    def claude(self, **kv) -> dict:
        at = self.root / "claude.json"
        data = {**(json.loads(at.read_text()) if at.exists() else {}), **kv}
        at.write_text(json.dumps(data))
        return data

    def until(self, true, why, wait=40):
        end = time.monotonic() + wait
        while not true():
            if time.monotonic() > end:
                self.fail(f"{why}: {renew.read(self.paths.state)} {core.read_json(self.paths.state / 'assist/now.json', None)}")
            time.sleep(0.1)


class TestTheOrder(Updating):
    def test_it_takes_only_what_is_installed_here(self):
        renew.ask(self.paths, {})
        renew.do(self.paths)
        self.assertEqual(engine.info(self.engine)["version"], "0.2.0")
        self.assertEqual([x for x in self.claude()["asked"] if "list" not in x], ["plugin marketplace update some-shop", f"plugin update {workshop.BASE}@some-shop --scope user"])
        self.assertIn("updated itself from 0.1.0 to 0.2.0", renew.text(self.paths))

    def test_one_installation_that_cannot_be_updated_does_not_hold_the_others(self):
        user = self.claude()["installed"][0]
        self.claude(installed=[{**user, "scope": "project", "projectPath": str(self.root / "deleted")}, user], stale=["project"])
        renew.do(self.paths)
        self.assertEqual((engine.info(self.engine)["version"], renew.read(self.paths.state)["state"]), ("0.2.0", "done"))

    def test_an_order_with_anything_in_it_is_refused(self):
        for args in ({"url": "https://shop.example/x"}, {"version": "9"}):
            with self.assertRaisesRegex(core.DispatchError, "carries nothing"):
                errands.carry_out(core.Shell(), self.paths, "update", args)
        self.assertEqual(renew.read(self.paths.state), {})

    def test_what_did_not_work_is_said_and_tried_again_later(self):
        self.claude(broken=True)
        renew.do(self.paths)
        self.assertIn("no network", renew.text(self.paths))
        renew.hint(self.paths, "0.2.0")
        self.assertEqual(renew.read(self.paths.state)["state"], "failed", "not at every word")
        renew.write(self.paths.state, next=0)
        renew.hint(self.paths, "0.2.0")
        self.assertEqual(renew.read(self.paths.state)["state"], "asked")

    def test_an_old_or_the_same_main_computer_asks_for_nothing(self):
        for version in ("0.1.0", "0.0.9", "", None, "x"):
            renew.hint(self.paths, version)
        self.assertEqual(renew.read(self.paths.state), {})


class TestTheMoment(Updating):
    def setUp(self):
        super().setUp()
        self.keeper = renew.Keeper(self.paths)
        self.begun = []
        self.keeper.begin = lambda what: self.begun.append(what) or mock.Mock(pid=os.getpid())
        renew.ask(self.paths, {})

    def test_it_waits_for_agents_and_orders_at_work(self):
        self.keeper.step(["demo-1"])
        self.assertIn("demo-1", renew.text(self.paths))
        self.keeper.step(None)
        core.write_json(errands.book(self.paths.state) / "1-aaaaaaaaaaaa.json", {"id": "1-aaaaaaaaaaaa", "what": "merge", "args": {}, "state": "begun", "at": 1})
        self.keeper.step([])
        self.assertEqual(self.begun, [])
        (errands.book(self.paths.state) / "1-aaaaaaaaaaaa.json").unlink()
        self.keeper.step([])
        self.assertEqual(self.begun, ["renew"])

    def test_while_it_goes_on_no_agent_starts_and_a_word_still_passes(self):
        self.keeper.step([])
        begun = []
        for n, what in ((1, "start"), (2, "send")):
            core.write_json(errands.book(self.paths.state) / f"{n}-aaaaaaaaaaaa.json", {"id": f"{n}-aaaaaaaaaaaa", "what": what, "args": {"run": "x"}, "state": "new", "at": time.time()})
        errands.work_off(self.paths, {}, time.time(), lambda path: begun.append(path.name[0]) or mock.Mock(poll=lambda: None))
        self.assertEqual(begun, ["2"])

    def test_cut_off_in_the_middle_it_begins_again_but_not_for_ever(self):
        dead = subprocess.Popen(["true"])
        dead.wait()
        self.keeper.begin = lambda what: self.begun.append(what) or mock.Mock(pid=dead.pid, poll=lambda: -9)
        for _ in range(12):
            self.keeper.step([])
        self.assertEqual((len(self.begun), renew.read(self.paths.state)["state"]), (renew.TRIES, "failed"))

    def test_killed_while_this_very_process_started_itself_again_it_is_not_at_work_for_ever(self):
        dead = subprocess.Popen(["true"])  # nobody has waited for it: a zombie still answers to its number
        self.addCleanup(dead.wait)
        time.sleep(0.5)
        renew.write(self.paths.state, state="working", pid=dead.pid, at=time.time())
        self.assertFalse(renew.under_way(self.paths.state))

    def test_a_number_that_another_program_has_now_does_not_hold_the_orders_for_ever(self):
        renew.write(self.paths.state, state="working", pid=os.getpid(), at=time.time() - renew.LONGEST - 1)
        self.assertFalse(renew.under_way(self.paths.state))
        self.keeper.step(None)
        self.assertEqual(renew.read(self.paths.state)["state"], "asked")

    def test_moved_from_claude_code_to_codex_it_stays_and_removed_there_too_it_goes(self):
        renew.look(self.paths)
        with mock.patch("codex_wake.keep_both"):
            renew.refresh(self.engine, self.source, codex=True)
        self.claude(installed=[])
        for _ in range(3):
            renew.look(self.paths)
        self.assertFalse(self.keeper.gone())
        core.write_json(renew.file(self.paths.state, "codex"), {"path": str(self.root / "no/longer")})
        for _ in range(2):
            renew.look(self.paths)
        self.assertTrue(self.keeper.gone())

    def test_the_plugin_is_removed_only_when_it_is_missing_twice(self):
        for found, gone in ((True, False), (False, False), (False, True)):
            if not found:
                self.claude(installed=[])
            renew.look(self.paths)
            self.assertEqual(self.keeper.gone(), gone)

    def test_installed_again_after_it_was_removed_it_stays(self):
        renew.look(self.paths)
        there = self.claude()["installed"]
        self.claude(installed=[])
        renew.look(self.paths)
        renew.look(self.paths)
        self.claude(installed=there)
        keeper = renew.Keeper(self.paths)
        keeper.begin = lambda what: renew.look(self.paths)
        self.assertFalse(keeper.gone())
        self.assertFalse(keeper.gone())

    def test_an_installation_for_codex_alone_is_not_taken_for_a_removed_one(self):
        self.claude(installed=[])
        for _ in range(3):
            renew.look(self.paths)
        self.assertFalse(self.keeper.gone())

    def test_an_old_chat_does_not_bring_the_old_version_back(self):
        renew.do(self.paths)
        with mock.patch("codex_wake.keep_both"):
            renew.refresh(self.engine, self.source)
        self.assertEqual(engine.info(self.engine)["version"], "0.2.0")


class TestTheWholeWay(Updating):
    def test_a_version_an_old_chat_has_brought_back_does_not_stay(self):
        renew.do(self.paths)
        engine.sync(self.engine, self.source, "0.1.0")  # the code of an old version asks nobody
        renew.settle(self.paths, (), lambda: (), "0.2.0")
        self.assertEqual(engine.info(self.engine)["version"], "0.2.0")
        self.claude(installed=[{"id": f"{workshop.BASE}@some-shop", "version": "0.1.0", "scope": "user", "installPath": str(self.source.parent)}])
        engine.sync(self.engine, self.source, "0.1.0")
        renew.settle(self.paths, (), lambda: (), "0.2.0")
        self.assertEqual(engine.info(self.engine)["version"], "0.1.0", "the person has installed the old one: it stays")

    def test_a_newer_main_computer_is_enough_and_the_connection_comes_back(self):
        process = subprocess.Popen([sys.executable, "-B", str(self.engine / "tools/dispatch/assist.py"), "serve", str(self.paths.state)], cwd="/", stderr=subprocess.PIPE)
        self.addCleanup(process.stderr.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.until(lambda: engine.info(self.engine)["version"] == "0.2.0", "it has not updated itself")
        at = time.time()
        self.until(lambda: (core.read_json(self.paths.state / "assist/now.json", None) or {}).get("heard", 0) > at + 6, "it has not come back")
        self.assertIsNone(process.poll(), "the same process goes on with the new code")
        self.claude(installed=[])
        renew.look(self.paths)
        renew.look(self.paths)
        self.assertEqual(process.wait(30), 0, "the plugin is removed: it leaves")
        self.assertFalse(assist.running(self.paths.state))
        self.assertTrue(machines.helper(self.paths.state), "what is the person's stays")


if __name__ == "__main__":
    unittest.main()
