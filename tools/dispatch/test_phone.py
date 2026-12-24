"""The page on the phone through Tailscale: who the server lets in, and when the command gives a link."""
import copy
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import page_mode  # noqa: E402
import page_server  # noqa: E402
import page_settings  # noqa: E402
import page_words  # noqa: E402
import phone  # noqa: E402
from test_live_page import PageBase  # noqa: E402

NAME, LOGIN, KEY = "board.tail1234.ts.net", "me@example.com", "k" * 43
OTHER = NAME.replace("board", "other")
WHO = {"name": NAME, "login": LOGIN}
STATUS = {"Version": "1.104.4-tabc-gdef", "BackendState": "Running", "Self": {"DNSName": NAME + ".", "UserID": 7}, "User": {"7": {"LoginName": LOGIN}}, "CertDomains": [NAME]}
SERVE = {"TCP": {"443": {"HTTPS": True}}, "Web": {f"{NAME}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8377"}}}}}
# what `tailscale serve` adds to a request of the owner's phone
THROUGH = [("Host", NAME), ("X-Forwarded-Host", NAME), ("X-Forwarded-Proto", "https"), ("X-Forwarded-For", "10.0.0.9"), ("Tailscale-User-Login", LOGIN)]


def but(*changed, without=()):
    names = {n.lower() for n, _ in changed} | {n.lower() for n in without}
    return [h for h in THROUGH if h[0].lower() not in names] + [h for h in changed if h[1] is not None]


class TestDoor(PageBase):
    def open(self, who=WHO, network=False):
        data = {"key": KEY, "port": 0, "network": network, "on": True, **({"phone": who} if who else {})}
        self.server = page_server.Server(self.paths, page_settings.save(self.paths, data), self.sh)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.here = f"127.0.0.1:{self.server.server_port}"

    def ask_page(self, headers, method="GET", path="data", body=b""):
        link = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        link.putrequest(method, f"/{KEY}/{path}", skip_host=True, skip_accept_encoding=True)
        for name, value in headers:
            link.putheader(name, value)
        link.endheaders(body)
        code = link.getresponse().status
        link.close()
        return code

    def press(self, headers):
        body = json.dumps({"id": "report"}).encode()
        return self.ask_page([*headers, ("Content-Type", "application/json"), ("Content-Length", str(len(body)))], "POST", "press", body)

    def test_the_allowed_name_and_this_computer_get_in_and_the_page_stays_here(self):
        self.open()
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertEqual((self.ask_page(THROUGH), self.ask_page(THROUGH, path=""), self.ask_page([("Host", self.here)])), (200, 200, 200))

    def test_everything_else_is_refused(self):
        self.open()
        for why, headers in (
            ("another name", but(("Host", "other.tail1234.ts.net"), ("X-Forwarded-Host", "other.tail1234.ts.net"))),
            ("the name inside a longer one", but(("Host", NAME + ".evil.example"), ("X-Forwarded-Host", NAME + ".evil.example"))),
            ("a port", but(("Host", NAME + ":8377"), ("X-Forwarded-Host", NAME + ":8377"))),
            ("two hosts", [*THROUGH, ("Host", NAME)]), ("two hosts, one of this computer", [("Host", self.here), *THROUGH]), ("no host", but(without=["Host"])),
            ("plain http", but(("X-Forwarded-Proto", "http"))), ("unknown protocol", but(without=["X-Forwarded-Proto"])), ("two protocols", [*THROUGH, ("X-Forwarded-Proto", "http")]),
            ("straight, past Tailscale", [("Host", NAME)]), ("the names differ", but(("X-Forwarded-Host", "evil.example"))),
            ("another person", but(("Tailscale-User-Login", "other@example.com"))), ("nobody", but(without=["Tailscale-User-Login"])), ("an empty login", but(("Tailscale-User-Login", ""))),
            ("two logins", [*THROUGH, ("Tailscale-User-Login", "other@example.com")]), ("Funnel", [*THROUGH, ("Tailscale-Funnel-Request", "?1")]),
        ):
            with self.subTest(why):
                self.assertEqual(self.ask_page(headers), 403)

    def test_a_proxied_request_never_passes_for_this_computer(self):
        """`tailscale serve` hands on any Host: a device of another person could name 127.0.0.1 and go round the check of the login."""
        for who, network in ((WHO, False), (None, False), (None, True)):
            self.open(who, network)
            for name, value in (("X-Forwarded-For", "127.0.0.1"), ("X-Forwarded-Host", NAME), ("X-Forwarded-Proto", "https"), ("Forwarded", f"host={NAME};proto=https"),
                                ("Tailscale-User-Login", LOGIN), ("tailscale_user_login", LOGIN), ("Tailscale-Funnel-Request", "?1")):
                with self.subTest(name, who=who, network=network):
                    self.assertEqual(self.ask_page([("Host", self.here), (name, value)]), 403)
            self.assertEqual(self.ask_page([("Host", self.here), *THROUGH[1:]]), 403)

    def test_not_let_in_until_allowed_and_not_when_the_page_is_open_to_the_network(self):
        for who, network in ((None, False), (WHO, True)):
            self.open(who, network)
            self.assertEqual(self.ask_page(THROUGH), 403)

    def test_a_press_only_from_the_page_at_its_https_address(self):
        page_words.note(self.paths, "report", kind="read", title="Why tomatoes froze", why="You asked", link="https://shop.example/r")
        self.open()
        for origin in ("http://" + NAME, f"https://{OTHER}", "https://evil.example", f"https://{NAME}:8377", f"http://{self.here}", "null", ""):
            with self.subTest(origin):
                self.assertEqual(self.press([*THROUGH, ("Origin", origin)]), 403)
        self.assertEqual((self.press(THROUGH), self.press([*THROUGH, ("Origin", "https://" + NAME), ("Origin", "https://evil.example")])), (403, 403))
        self.assertEqual(self.press([("Host", self.here), ("Origin", "https://" + NAME)]), 403)
        self.assertEqual(self.press([*THROUGH, ("Origin", "https://" + NAME)]), 200)

    def test_spoilt_settings_let_nobody_in_and_keep_the_link(self):
        for bad in ({"name": "*.ts.net", "login": LOGIN}, {"name": NAME, "login": ""}, {"name": NAME}, "x", {"name": "evil.example", "login": LOGIN}):
            page_settings.save(self.paths, {"key": KEY, "port": 1, "network": False, "on": True, "phone": bad})
            self.assertEqual(page_settings.settings(self.paths), {"key": KEY, "port": 1, "network": False, "on": True, "mode": "local"})


def changed(data, **new):
    return {**copy.deepcopy(data), **new}


class TestLook(unittest.TestCase):
    def look(self, status=STATUS, serve=SERVE, name="", port=8377, beyond=(), also=None):
        with mock.patch.object(phone, "ask", side_effect=lambda *a: status if a == ("status",) else serve), mock.patch.object(phone, "beyond", side_effect=lambda at: at in beyond):
            return phone.look(port, name, also)

    def test_all_is_right(self):
        self.assertEqual(self.look(), (WHO, []))
        self.assertEqual(self.look(name=NAME), (WHO, []))
        self.assertEqual(self.look(serve={"Foreground": {"s": SERVE}})[1], [])

    def refused(self, word, **how):
        with self.subTest(word):
            self.assertIn(word, "\n".join(self.look(**how)[1]))

    def test_what_is_in_the_way(self):
        web = lambda handlers, at=f"{NAME}:443": {"TCP": {"443": {"HTTPS": True}}, "Web": {at: {"Handlers": handlers}}}  # noqa: E731
        good = {"/": {"Proxy": "http://127.0.0.1:8377"}}
        self.refused("Funnel", serve=changed(SERVE, AllowFunnel={f"{NAME}:443": True}))
        self.refused("Funnel", serve=changed(SERVE, Foreground={"s": {"AllowFunnel": {f"{NAME}:8443": True}}}))
        self.assertEqual(self.look(serve=changed(SERVE, AllowFunnel={f"{NAME}:443": False}))[1], [])
        self.refused("not hand the page on yet", serve={})
        self.refused("nobody has declared", serve=web({"/": {"Proxy": "http://127.0.0.1:3000"}}))
        self.refused("nobody has declared", port=8378)
        self.refused("/files", serve=web({**good, "/files": {"Path": "/Users"}}))
        self.refused(":8443", serve=changed(SERVE, Web={**SERVE["Web"], f"{NAME}:8443": {"Handlers": good}}))  # its port has no https
        self.refused("Funnel", serve=changed(SERVE, Services={"svc:x": {"AllowFunnel": {f"{NAME}:443": True}}}))
        self.refused("port 22", serve=changed(SERVE, TCP={**SERVE["TCP"], "22": {"TCPForward": "127.0.0.1:22"}}))
        self.refused("nobody has declared", serve=changed(SERVE, Services={"svc:x": SERVE}))
        self.refused("nobody has declared", serve=changed(SERVE, TCP={"443": {"HTTP": True}}))
        for old in ("1.104.3", "1.98.9-t1", "0.9.0", "", None):
            self.refused("too old" if old else "unknown version", status=changed(STATUS, Version=old))
        for new in ("1.104.4", "1.110.0-t1", "2.0.0"):
            self.assertEqual(self.look(status=changed(STATUS, Version=new))[1], [])
        self.refused("not connected", status=changed(STATUS, BackendState="Stopped"))
        self.refused("https is off", status=changed(STATUS, CertDomains=None))
        self.refused("MagicDNS", status=changed(STATUS, Self={"DNSName": "", "UserID": 7}))
        self.refused("not signed in as a person", status=changed(STATUS, Self={**STATUS["Self"], "Tags": ["tag:mac"]}))
        self.refused("is not the name of this computer", name="other.tail1234.ts.net")

    def test_a_declared_neighbour_is_let_be_and_nothing_else(self):
        """Another page beside the board: the check took it for a stranger and advised to take everything off."""
        ours, notes, also = SERVE["Web"][f"{NAME}:443"]["Handlers"], {"Proxy": "http://127.0.0.1:8500"}, {"/notes": 8500}
        beside = lambda handlers: changed(SERVE, Web={f"{NAME}:443": {"Handlers": {**ours, **handlers}}})  # noqa: E731
        both = beside({"/notes": notes})
        self.assertEqual(self.look(serve=both, also=also), (WHO, []))
        self.assertEqual(self.look(serve=beside({"/notes/": notes}), also=also), (WHO, []))
        self.assertEqual(self.look(also=also), (WHO, []), "declared, not there yet")
        self.refused("dispatch page --also /notes=8500", serve=both)
        self.refused("--set-path=/notes off", serve=both)
        self.refused("listens beyond this computer", serve=both, also=also, beyond=(8500,))
        self.refused("Funnel", serve=changed(both, AllowFunnel={f"{NAME}:443": True}), also=also)
        self.refused("does not hand the page on yet", serve=changed(SERVE, Web={f"{NAME}:443": {"Handlers": {"/notes": notes}}}), also=also)
        for why, serve in (("another port", beside({"/notes": {"Proxy": "http://127.0.0.1:5000"}})), ("another path", beside({"/other": notes})), ("a folder", beside({"/notes": {"Path": "/Users"}})),
                           ("not this computer", beside({"/notes": {"Proxy": "http://other.example:8500"}})), ("a lookalike", beside({"/notes": {"Proxy": "http://127.0.0.1:8500@evil.example"}})),
                           ("another port of the name", {"TCP": {**SERVE["TCP"], "8443": {"HTTPS": True}}, "Web": {**SERVE["Web"], f"{NAME}:8443": {"Handlers": {"/notes": notes}}}}),
                           ("another name", changed(SERVE, Web={**SERVE["Web"], "x.tail1234.ts.net:443": {"Handlers": {"/notes": notes}}})), ("a service", changed(SERVE, Services={"svc:x": both}))):
            with self.subTest(why):
                self.refused("nobody has declared", serve=serve, also=also)

    def test_no_advice_takes_everything_off(self):
        said = []
        for serve in (changed(SERVE, AllowFunnel={f"{NAME}:443": True, f"{NAME}:8443": True}), changed(SERVE, TCP={**SERVE["TCP"], "22": {"TCPForward": "127.0.0.1:22"}}), changed(SERVE, Services={"svc:x": {}}),
                      changed(SERVE, Web={f"{NAME}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:1"}, "/a": {"Path": "/x"}}}}), {}):
            said += self.look(serve=serve)[1]
        self.assertGreaterEqual(len(said), 5)
        self.assertNotIn("reset", "\n".join(said))

    def test_who_listens_beyond_this_computer(self):
        import socket
        here = page_settings.address()
        if not here:
            self.skipTest("no network")
        for bind, want in (("127.0.0.1", False), ("0.0.0.0", True)):
            with socket.socket() as s:
                s.bind((bind, 0))
                s.listen()
                self.assertEqual(phone.beyond(s.getsockname()[1]), want, bind)

    def test_the_program_itself(self):
        here = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, here)
        fake = here / "tailscale"
        for script, want in (("echo '{\"a\": 1}'", {"a": 1}), ("echo null", {}), ("echo '{}'", {}), ("echo 'not json'", None), ("echo '{}'; exit 1", None), ("echo '[]'", None)):
            fake.write_text(f"#!/bin/sh\n[ \"$TAILSCALE_BE_CLI$*\" = '1serve status --json' ] || exit 3\n{script}\n")
            fake.chmod(0o755)
            with self.subTest(script), mock.patch.dict(os.environ, {"PATH": f"{here}:/bin"}):
                if want is None:
                    self.assertRaises(phone.Unknown, phone.ask, "serve", "status")
                else:
                    self.assertEqual(phone.ask("serve", "status"), want)
        with mock.patch.object(phone.shutil, "which", return_value=None), mock.patch.object(phone, "APP", str(here / "none")):
            self.assertIn("not installed", phone.look(8377)[1][0])


class TestCommand(PageBase):
    def setUp(self):
        super().setUp()
        self.status, self.serve = STATUS, SERVE
        for what, name, value in ((page_server, "ensure", lambda paths: None), (page_server, "serves", lambda *a: True), (page_mode, "answers", lambda data: True),
                                  (page_mode.time, "sleep", lambda s: None), (phone, "ask", lambda *a: self.status if a == ("status",) else self.serve)):
            patch = mock.patch.object(what, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        page_settings.save(self.paths, {"key": KEY, "port": 8377, "network": False, "on": True})
        self.link = f"https://{NAME}/{KEY}/"

    def say(self, **how):
        return "\n".join(page_mode.command(self.paths, **how))

    def test_one_command_opens_and_one_closes(self):
        self.assertNotIn("ts.net", self.say())
        self.assertIn(self.link, self.say(mode="tailscale"))
        self.assertEqual(page_settings.settings(self.paths)["phone"], WHO)
        self.assertIn(self.link, self.say())
        said = self.say(mode="local")
        self.assertIn("The phone is refused now", said)
        self.assertNotIn("ts.net", said)
        self.assertNotIn("phone", page_settings.settings(self.paths))
        self.assertNotIn("refused now", self.say())

    def test_no_link_and_no_change_when_something_is_in_the_way(self):
        self.serve = changed(SERVE, AllowFunnel={f"{NAME}:443": True})
        with self.assertRaisesRegex(core.DispatchError, "Funnel"):
            self.say(mode="tailscale")
        self.assertNotIn("phone", page_settings.settings(self.paths))
        self.serve = SERVE
        self.assertEqual(page_settings.settings(self.paths)["mode"], "local")
        self.assertRaises(core.DispatchError, self.say, mode="tailscale", network="on")

    def test_a_neighbour_is_declared_once_and_stays_through_the_modes(self):
        self.serve = changed(SERVE, Web={f"{NAME}:443": {"Handlers": {**SERVE["Web"][f"{NAME}:443"]["Handlers"], "/notes": {"Proxy": "http://127.0.0.1:8500"}}}})
        with self.assertRaisesRegex(core.DispatchError, "--also /notes=8500"):
            self.say(mode="tailscale")
        said = self.say(mode="tailscale", also=["/notes=8500"])
        self.assertIn(self.link, said)
        self.assertIn(f"https://{NAME}/notes/", said)
        self.say(mode="local")
        self.assertIn(self.link, self.say(mode="tailscale"))
        self.assertNotIn(self.link, self.say(also=["/notes=off"]))
        self.assertNotIn("also", page_settings.settings(self.paths))
        for bad in ("/=8500", "notes=8500", "/notes", "/notes=0", "/notes=70000", "/notes=8377", "/a/../b=1", "/notes=x", "/none=off", "/Notes x=1"):
            self.assertRaises(core.DispatchError, self.say, also=[bad])
        page_settings.save(self.paths, {**page_settings.settings(self.paths), "also": {"/": 1, "/ok": 8500, "/x": "8500", "/y": True, "/board": 8377}})
        self.assertEqual(page_settings.settings(self.paths)["also"], {"/ok": 8500})

    def test_what_changed_later_takes_the_link_away(self):
        self.say(mode="tailscale")
        self.assertNotIn(self.link, self.say(port=9000), "Tailscale still leads to the old port")
        self.say(port=8377)
        self.serve = {}
        self.assertNotIn(self.link, self.say())
        self.serve, self.status = SERVE, changed(STATUS, User={"7": {"LoginName": "new@example.com"}})
        self.assertIn("somebody else", self.say())
        self.assertRaises(core.DispatchError, self.say, network="on")
        self.assertIn("http://", self.say(mode="local", network="on"))


if __name__ == "__main__":
    unittest.main()
