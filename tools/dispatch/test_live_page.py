"""The live page: what it shows, who gets it, and that a copied answer is a consent only by the ordinary rules."""
import http.client
import ipaddress
import json
import os
import shutil
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import live_page  # noqa: E402
import page_server  # noqa: E402
import page_words  # noqa: E402
import test_dispatch as td  # noqa: E402

ASK = "publish the new version to the site · yes / no · yes"


class PageBase(td.Base):
    def setUp(self):
        super().setUp()
        self.rid = self.start()["run_id"]
        self.alive("working")

    def alive(self, state):
        self.sh.terminals = [{"handle": "own_1", "paneKey": "tab1:leaf1"}]
        self.sh.agents = [{"paneKey": "tab1:leaf1", "state": state, "updatedAt": time.time() * 1000}]

    def ask(self, text=ASK, state="done"):
        self.write_status(self.rid, state=state, needs_owner=text)
        core.sync_asks(self.paths)

    def view(self):
        return live_page.view(self.paths, core.snapshot(self.sh), time.time())


class TestWhatIsShown(PageBase):
    def test_a_question_without_words_of_the_dispatcher_and_with_them(self):
        self.ask("look at the paint samples https://shop.example/a?b=1 · fine / redo · take the blue one")
        it = self.view()["waiting"][0]
        self.assertEqual((it["title"], it["link"], it["copy"], it["whole"]), ("look at the paint samples", "https://shop.example/a?b=1", "1 · look at the paint samples: go", True))
        page_words.note(self.paths, "1", title="Paint for the door.", about="Do you like them?", answer="yes, take the blue one")
        it = self.view()["waiting"][0]
        self.assertEqual((it["about"], it["copy"]), ("Do you like them?", "1 · Paint for the door: yes, take the blue one"))
        page_words.note(self.paths, "1", answer="")
        it = self.view()["waiting"][0]
        self.assertEqual((it["copy"], it["whole"]), ("1 · Paint for the door: ", False), "nothing to recommend: only the beginning")

    def test_a_step_of_the_person_is_never_answered_for_them(self):
        self.ask("do: sign in to the console · now / later · now")
        it = self.view()["waiting"][0]
        self.assertEqual((it["title"], it["copy"], it["whole"]), ("sign in to the console", "1 · sign in to the console: ", False))

    def test_an_answered_or_withdrawn_question_leaves_by_itself(self):
        self.ask()
        page_words.note(self.paths, "1", title="The new version")
        core.cmd_answer(self.sh, self.paths, 1, "go")
        self.assertEqual(self.view()["waiting"], [])
        self.ask("another one · yes / no · yes")
        self.assertEqual(len(self.view()["waiting"]), 1)
        self.write_status(self.rid, needs_owner="none")  # the watcher has not compared the list yet
        self.assertEqual(self.view()["waiting"], [])

    def test_items_without_a_number_stay_until_dropped(self):
        page_words.note(self.paths, "posters", title="Print two posters tomorrow", answer="done")
        self.assertEqual(self.view()["waiting"][0]["copy"], "«Print two posters tomorrow»: done")
        page_words.note(self.paths, "posters", drop=True)
        self.assertEqual(self.view()["waiting"], [])

    def test_work_is_only_what_goes_on(self):
        how = lambda: [w["how"] for w in self.view()["working"]]  # noqa: E731
        self.write_status(self.rid, state="active")
        self.assertEqual(how(), ["works"])
        self.write_status(self.rid, state="idle")
        self.assertEqual(how(), ["rests"])
        self.write_status(self.rid, state="active", needs_owner=ASK)
        self.assertEqual(how(), ["works"], "it asked and goes on")
        for state in ("done", "idle", "blocked"):
            self.write_status(self.rid, state=state, needs_owner=ASK)
            self.assertEqual(how(), [], f"{state}: only the person is waited for")
        self.write_status(self.rid, state="done")
        self.assertEqual(how(), [])
        core.write_json(self.paths.sent / f"{self.rid}.json", time.time() + 5)
        self.assertEqual(how(), ["works"], "it has got a new message")
        self.sh.terminals = []
        self.assertEqual(how(), ["stopped"])

    def test_steps(self):
        with self.assertRaisesRegex(core.DispatchError, "5 at most"):
            page_words.steps(self.paths, list("abcdef"))
        page_words.steps(self.paths, ["one", "two"])
        self.assertEqual(self.view()["next"], ["one", "two"])


class TestConsent(PageBase):
    def approvals(self):
        return core.load_run(self.paths, self.rid).get("approvals") or []

    def test_the_copied_answer_is_a_consent_and_only_its_own_words_are_judged(self):
        self.ask()
        page_words.note(self.paths, "1", title="Not now: the version after the holidays", answer="yes, publish to the site")
        it = core.cmd_answer(self.sh, self.paths, 1, self.view()["waiting"][0]["copy"])
        self.assertIsNone(it["no_consent"])
        self.assertEqual([(a["words"], a["targets"]) for a in self.approvals()], [("yes, publish to the site", ["site"])])
        self.assertEqual(it["seen_as"], "Not now: the version after the holidays")

    def test_what_the_person_changed_is_judged_with_the_rest(self):
        for said in ("1 · The new version: yes, but tomorrow", "wait. 1 · The new version: yes", "1 · The old version: yes", "1 · The new version:", "2 · The new version: yes"):
            with self.subTest(said=said):
                self.ask("none")
                self.ask()
                n = core.load_asks(self.paths)["items"][-1]["n"]
                page_words.note(self.paths, str(n), title="The new version")
                core.cmd_answer(self.sh, self.paths, n, said.replace("1 ·", f"{n} ·").replace("2 ·", f"{n + 1} ·"))
                self.assertEqual(self.approvals(), [])

    def test_consent_without_a_number(self):
        self.ask()
        self.assertEqual(core.cmd_approve(self.paths, self.rid, "publish", "1 · publish the new version to the site: yes, publish to the site"), ["site"])

    def test_an_answer_that_would_open_nothing_is_refused_when_written(self):
        self.ask()
        for answer in ("yes, but tomorrow", "sounds good", "yes, after the check"):
            with self.subTest(answer=answer), self.assertRaisesRegex(core.DispatchError, "would give no consent to publish"):
                page_words.note(self.paths, "1", title="The new version", answer=answer)
        page_words.note(self.paths, "1", title="The new version", answer="no, not now")
        self.assertEqual(self.approvals(), [], "trying an answer is not giving it")

    def test_agents_do_not_write_the_page(self):
        with mock.patch.dict(os.environ, {"UML_ROLE": "lead"}):
            for cmd in ("page", "note", "next"):
                with self.assertRaisesRegex(core.DispatchError, "the dispatcher does this"):
                    core.require_dispatcher(cmd, {}, self.paths)


class TestDoor(PageBase):
    def open(self, network=False, here="127.0.0.1"):
        data = page_server.save(self.paths, {"key": "k" * 43, "port": 0, "network": network, "on": True})
        self.server = page_server.Server(self.paths, data, self.sh)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port

    def get(self, path, host=None, method="GET"):
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        link.putrequest(method, path, skip_host=True)
        if host != "":
            link.putheader("Host", host or f"127.0.0.1:{self.port}")
        link.endheaders()
        got = link.getresponse()
        body = got.read().decode()
        link.close()
        return got.status, body, got.headers

    def test_only_with_the_secret(self):
        self.open()
        key = "k" * 43
        self.assertEqual(self.get(f"/{key}/")[0], 200)
        self.assertEqual(self.get(f"/{key}/data")[0], 200)
        for path in ("/", "/data", f"/{'k' * 42}/", f"/{key}k/data", f"/?{key}", "/favicon.ico", f"/{key}/../data", f"/{key}/page.html", f"/{key}/key.json", "/%E4/data"):
            with self.subTest(path=path):
                code, body, _ = self.get(path)
                self.assertEqual((code, body), (403, "Refused.\n"))

    def test_a_foreign_host_is_refused(self):
        for network in (False, True):
            self.open(network)
            for host in ("evil.example", f"evil.example:{self.port}", "127.0.0.1", f"127.0.0.1:{self.port + 1}", f"127.0.0.1.evil.example:{self.port}", ""):
                with self.subTest(host=host, network=network):
                    self.assertEqual(self.get(f"/{'k' * 43}/data", host)[0], 403)

    def test_nothing_can_be_done_through_it(self):
        self.open()
        for method in ("POST", "PUT", "DELETE", "HEAD", "OPTIONS"):
            with self.subTest(method=method):
                self.assertEqual(self.get(f"/{'k' * 43}/data", method=method)[0], 405)

    def test_a_public_address_is_refused_and_the_network_is_closed_by_default(self):
        self.open()
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        PUBLIC = str(ipaddress.ip_network("10.0.0.0/8").broadcast_address + 1)  # the first one past the home addresses
        for network, peer, want in ((True, "10.0.0.7", True), (True, PUBLIC, False), (False, "10.0.0.7", False), (False, "127.0.0.1", True)):
            asked = mock.Mock(client_address=(peer, 1), server=mock.Mock(data={"network": network}, names={"localhost"}, server_port=80))
            asked.headers.get.return_value, asked.headers.get_all.return_value = "localhost:80", ["localhost:80"]
            asked.connection.getsockname.return_value = ("10.0.0.2", 80)
            with self.subTest(network=network, peer=peer):
                self.assertEqual(page_server.Handler.allowed(asked), want)

    def test_texts_are_data_and_nothing_comes_from_outside(self):
        self.ask("<script>alert(1)</script> · yes / no · yes")
        self.open()
        code, body, headers = self.get(f"/{'k' * 43}/data")
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(json.loads(body)["waiting"][0]["title"], "<script>alert(1)</script>")
        code, body, headers = self.get(f"/{'k' * 43}/")
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("unsafe", headers["Content-Security-Policy"])
        self.assertEqual((headers["Cache-Control"], headers["Referrer-Policy"]), ("no-store", "no-referrer"))
        self.assertNotRegex(body, r"innerHTML|insertAdjacentHTML|document\.write|(?:src|href)=\"(?!data:)")

    def test_the_link_is_kept_and_closed_to_others(self):
        first = page_server.settings(self.paths)
        self.assertEqual(page_server.settings(self.paths), first)
        self.assertGreaterEqual(len(first["key"]), 43)
        self.assertFalse(first["network"])
        self.assertEqual((live_page.folder(self.paths) / "key.json").stat().st_mode & 0o777, 0o600)


class TestLife(PageBase):
    def test_one_server_and_it_leaves_when_switched_off(self):
        page_server.save(self.paths, {**page_server.settings(self.paths), "port": page_server.free_port()})
        self.assertFalse(page_server.running(self.paths))
        first = threading.Thread(target=page_server.serve, args=(self.paths, 1, 0.05))
        first.start()
        end = time.time() + 5
        while not page_words.answers(page_server.settings(self.paths)) and time.time() < end:
            time.sleep(0.05)
        self.assertTrue(page_server.running(self.paths))
        self.assertEqual(page_server.serve(self.paths, wait=0), 0, "the second one leaves at once")
        with mock.patch.object(core, "is_off", return_value=True):
            first.join(5)
        self.assertFalse(first.is_alive())
        self.assertFalse(page_server.running(self.paths))

    def test_new_settings_are_served_at_once_and_not_by_the_previous_server(self):
        """`page --network on` used to be answered by the server on its way out, and nobody started the next one."""
        page_server.save(self.paths, {**page_server.settings(self.paths), "port": page_server.free_port()})
        born = []

        def ensure(paths):
            if not page_server.running(paths):
                born.append(threading.Thread(target=page_server.serve, args=(paths, 1, 0.05)))
                born[-1].start()
        with mock.patch.object(page_server, "ensure", ensure), mock.patch.object(page_server.time, "sleep", side_effect=page_server.time.sleep):
            page_words.command(self.paths)
            page_words.command(self.paths, new_link=True)
            data = page_server.settings(self.paths)
            time.sleep(0.6)  # the previous one has had the time to leave
            self.assertEqual(len(born), 2)
            self.assertTrue(born[1].is_alive() and page_words.answers(data) and page_server.serves(self.paths, data))
            self.assertNotIn(data["key"], (live_page.folder(self.paths) / page_server.SERVED).read_text())
        with mock.patch.object(core, "is_off", return_value=True):
            [t.join(5) for t in born]

    def test_the_data_of_the_page_as_one_json(self):
        page_words.steps(self.paths, ["Release the shop"])
        said = page_words.as_json(self.sh, self.paths)
        self.assertEqual(json.loads(said)["next"], live_page.view(self.paths, None, time.time())["next"])
        self.assertIn("Release the shop", said)
        self.assertNotIn(page_server.settings(self.paths)["key"], said)

    def test_a_deleted_state_is_not_made_again(self):
        shutil.rmtree(self.paths.state)
        page_server.ensure(self.paths)
        self.assertEqual(page_server.serve(self.paths, wait=0), 0)
        self.assertFalse(self.paths.state.exists())


if __name__ == "__main__":
    unittest.main()
