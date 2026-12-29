"""The server of the live page: who gets it, what a press can do, and how the server lives."""
import http.client
import ipaddress
import json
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
import page_mode  # noqa: E402
import page_server  # noqa: E402
import page_settings  # noqa: E402
import page_words  # noqa: E402
from test_live_page import PageBase  # noqa: E402


class TestDoor(PageBase):
    def open(self, network=False, here="127.0.0.1"):
        data = page_settings.save(self.paths, {"key": "k" * 43, "port": 0, "network": network, "on": True})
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
        for method in ("PUT", "DELETE", "HEAD", "OPTIONS"):
            with self.subTest(method=method):
                self.assertEqual(self.get(f"/{'k' * 43}/data", method=method)[0], 405)

    def post(self, said, path="press", key="k" * 43, **headers):
        body = said if isinstance(said, bytes) else json.dumps(said).encode()
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        link.request("POST", f"/{key}/{path}", body, {"Origin": f"http://127.0.0.1:{self.port}", "Content-Type": "application/json", **headers})
        return link.getresponse().status

    def test_a_press_closes_a_report_and_only_from_the_page_itself(self):
        self.ask()
        page_words.note(self.paths, "report", kind="read", title="Why tomatoes froze", why="You asked", link="https://shop.example/r")
        self.open()
        ids = lambda: [it["id"] for it in self.view()["waiting"]]  # noqa: E731
        for name, code in (("another site", self.post({"id": "report"}, Origin="http://evil.example")), ("a form", self.post({"id": "report"}, **{"Content-Type": "text/plain"})),
                           ("no origin", self.post({"id": "report"}, Origin="")), ("no secret", self.post({"id": "report"}, key="x" * 43)), ("the data", self.post({}, path="data")),
                           ("too long", self.post(b"{" + b" " * 2000 + b"}")), ("another host", self.post({"id": "report"}, Host="evil.example", Origin="http://evil.example"))):
            self.assertEqual((name, code), (name, 403))
        for said in (b"[", {"id": 1}, {"id": "1"}, ["report"], {"id": self.rid}):
            self.assertEqual(self.post(said), 409, f"{said}: a question of an agent and a run are not closed by a press")
        self.assertEqual(ids(), ["1", "report"])
        self.assertEqual(self.post({"id": "report"}), 200)
        self.assertEqual((ids(), [c["id"] for c in self.view()["closed"]]), (["1"], ["report"]))
        self.assertEqual(core.load_asks(self.paths)["items"][0]["status"], "open")
        self.assertEqual(self.post({"id": "report", "back": True}), 200)
        self.assertEqual((ids(), self.view()["closed"]), (["1", "report"], []))

    def test_a_public_address_is_refused_and_the_network_is_closed_by_default(self):
        self.open()
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        PUBLIC = str(ipaddress.ip_network("10.0.0.0/8").broadcast_address + 1)  # the first one past the home addresses
        for network, peer, want in ((True, "10.0.0.7", True), (True, PUBLIC, False), (False, "10.0.0.7", False), (False, "127.0.0.1", True)):
            asked = mock.Mock(client_address=(peer, 1), server=mock.Mock(data={"network": network}, names={"localhost"}, server_port=80))
            asked.headers.get.return_value, asked.headers.get_all.return_value = "localhost:80", ["localhost:80"]
            asked.headers.keys.return_value = ["Host"]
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
        first = page_settings.settings(self.paths)
        self.assertEqual(page_settings.settings(self.paths), first)
        self.assertGreaterEqual(len(first["key"]), 43)
        self.assertFalse(first["network"])
        self.assertEqual((live_page.folder(self.paths) / "key.json").stat().st_mode & 0o777, 0o600)


class TestLife(PageBase):
    def test_one_server_and_it_leaves_when_switched_off(self):
        page_settings.save(self.paths, {**page_settings.settings(self.paths), "port": page_settings.free_port()})
        self.assertFalse(page_server.running(self.paths))
        first = threading.Thread(target=page_server.serve, args=(self.paths, 1, 0.05))
        first.start()
        end = time.time() + 5
        while not page_mode.answers(page_settings.settings(self.paths)) and time.time() < end:
            time.sleep(0.05)
        self.assertTrue(page_server.running(self.paths))
        self.assertEqual(page_server.serve(self.paths, wait=0), 0, "the second one leaves at once")
        with mock.patch.object(core, "is_off", return_value=True):
            first.join(5)
        self.assertFalse(first.is_alive())
        self.assertFalse(page_server.running(self.paths))

    def test_new_settings_are_served_at_once_and_not_by_the_previous_server(self):
        """`page --network on` used to be answered by the server on its way out, and nobody started the next one."""
        page_settings.save(self.paths, {**page_settings.settings(self.paths), "port": page_settings.free_port()})
        born = []

        def ensure(paths):
            if not page_server.running(paths):
                born.append(threading.Thread(target=page_server.serve, args=(paths, 1, 0.05)))
                born[-1].start()
        with mock.patch.object(page_server, "ensure", ensure), mock.patch.object(page_server.time, "sleep", side_effect=page_server.time.sleep):
            page_mode.command(self.paths)
            page_mode.command(self.paths, new_link=True)
            data = page_settings.settings(self.paths)
            born[0].join(5)
            self.assertFalse(born[0].is_alive(), "the previous one leaves")
            end = time.time() + 5
            while sum(t.is_alive() for t in born) > 1 and time.time() < end:  # on a busy machine more than one was started; the lock leaves one
                time.sleep(0.05)
            self.assertEqual([t.is_alive() for t in born].count(True), 1)
            self.assertTrue(page_mode.answers(data) and page_server.serves(self.paths, data))
            self.assertNotIn(data["key"], (live_page.folder(self.paths) / page_server.SERVED).read_text())
        with mock.patch.object(core, "is_off", return_value=True):
            [t.join(5) for t in born]

    def test_the_data_of_the_page_as_one_json(self):
        page_words.steps(self.paths, ["Release the shop"])
        said = page_words.as_json(self.sh, self.paths)
        self.assertEqual(json.loads(said)["next"], live_page.view(self.paths, None, time.time())["next"])
        self.assertIn("Release the shop", said)
        self.assertNotIn(page_settings.settings(self.paths)["key"], said)

    def test_a_deleted_state_is_not_made_again(self):
        shutil.rmtree(self.paths.state)
        page_server.ensure(self.paths)
        self.assertEqual(page_server.serve(self.paths, wait=0), 0)
        self.assertFalse(self.paths.state.exists())


if __name__ == "__main__":
    unittest.main()
