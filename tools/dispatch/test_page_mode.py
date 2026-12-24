"""The three modes of the board: one switch, what it closes, and what the person hears of it."""
import http.client
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import page_mode  # noqa: E402
import page_server  # noqa: E402
import page_settings  # noqa: E402
import phone  # noqa: E402
from test_live_page import PageBase  # noqa: E402
from test_phone import KEY, NAME, SERVE, STATUS, THROUGH, WHO  # noqa: E402

OLD = {"key": KEY, "port": 8377, "network": False, "on": True}


class TestSettings(PageBase):
    def test_settings_older_than_the_modes_keep_the_link_and_the_way(self):
        for more, mode in (({}, "local"), ({"phone": WHO}, "tailscale"), ({"network": True}, "local")):
            page_settings.save(self.paths, {**OLD, **more})
            self.assertEqual(page_settings.settings(self.paths), {**OLD, **more, "mode": mode})

    def test_at_most_one_way_out_whatever_the_file_says(self):
        for said, want in (({"mode": "tailscale"}, {"mode": "local"}), ({"mode": "local", "phone": WHO}, {"mode": "local"}), ({"mode": "artifact", "phone": WHO, "network": True}, {"mode": "artifact"}),
                           ({"mode": "tailscale", "phone": WHO, "network": True}, {"mode": "tailscale", "phone": WHO}), ({"mode": ["x"]}, {"mode": "local"})):
            with self.subTest(said):
                page_settings.save(self.paths, {**OLD, **said})
                self.assertEqual(page_settings.settings(self.paths), {**OLD, **want})


class TestSwitch(PageBase):
    """With real servers: what the phone gets after a switch."""

    def setUp(self):
        super().setUp()
        self.born = []

        def ensure(paths):
            if not page_server.running(paths):
                self.born.append(threading.Thread(target=page_server.serve, args=(paths, 1, 0.05)))
                self.born[-1].start()
        self.port = page_settings.free_port()
        serve = {**SERVE, "Web": {f"{NAME}:443": {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{self.port}"}}}}}
        for what, name, value in ((page_server, "ensure", ensure), (phone, "ask", lambda *a: STATUS if a == ("status",) else serve)):
            patch = mock.patch.object(what, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        page_settings.save(self.paths, {**OLD, "port": self.port})
        self.addCleanup(self.stop)

    def stop(self):
        with mock.patch.object(core, "is_off", return_value=True):
            [t.join(5) for t in self.born]

    def say(self, **how):
        return "\n".join(page_mode.command(self.paths, sh=self.sh, **how))

    def by_phone(self):
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        link.putrequest("GET", f"/{KEY}/data", skip_host=True)
        for name, value in THROUGH:
            link.putheader(name, value)
        link.endheaders()
        return link.getresponse().status

    def test_the_phone_gets_in_only_in_its_mode(self):
        said = self.say()
        self.assertIn("Mode: local", said)
        self.assertIn(f"http://127.0.0.1:{self.port}/{KEY}/", said)
        for mode in ("artifact", "tailscale"):
            self.assertIn(f"--mode {mode}", said)
        self.assertEqual(self.by_phone(), 403)
        for leave in ("local", "artifact"):
            self.assertIn(f"https://{NAME}/{KEY}/", self.say(mode="tailscale"))
            self.assertEqual(self.by_phone(), 200)
            self.assertIn("The phone is refused now", self.say(mode=leave))
            self.assertEqual(self.by_phone(), 403)

    def test_the_home_network_belongs_to_local(self):
        self.assertIn("home network", self.say(network="on"))
        self.assertTrue(page_settings.settings(self.paths)["network"])
        self.assertIn("The home network is refused now", self.say(mode="artifact"))
        self.assertFalse(page_settings.settings(self.paths)["network"])
        with self.assertRaisesRegex(core.DispatchError, "part of the local mode"):
            self.say(network="on")

    def test_the_way_to_tailscale_is_named_when_something_is_missing(self):
        with mock.patch.object(phone, "ask", side_effect=phone.Unknown("Tailscale is not installed on this computer")), self.assertRaises(core.DispatchError) as no:
            self.say(mode="tailscale")
        self.assertRegex(str(no.exception), r"(?s)stays local.*not installed.*TAILSCALE\.md")
        self.assertTrue(page_mode.GUIDE.is_file())
        self.assertEqual(page_settings.settings(self.paths)["mode"], "local")


class TestGreeting(PageBase):
    def test_the_first_answer_has_the_link(self):
        with mock.patch.dict(os.environ, {"UML_PAGE": "1"}):
            said = page_mode.greeting(self.paths.state)
            self.assertIn(page_settings.links(page_settings.settings(self.paths))[0], said)
            page_settings.save(self.paths, {**OLD, "phone": WHO})
            self.assertNotIn(KEY, page_mode.greeting(self.paths.state))
            page_settings.save(self.paths, {**OLD, "on": False})
            self.assertEqual(page_mode.greeting(self.paths.state), "")
        with mock.patch.dict(os.environ, {"UML_PAGE": "0"}):
            self.assertEqual(page_mode.greeting(self.paths.state), "")


if __name__ == "__main__":
    unittest.main()
