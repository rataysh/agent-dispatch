"""The page loader against a server on this computer: what is closed is not asked, no connection is not a ban, a refusal is not repeated."""
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch  # noqa: E402

ROBOTS = "User-agent: *\nDisallow: /search\nDisallow: /*.pdf$\nAllow: /search/about\n\nUser-agent: Claude-User\nDisallow: /not-for-claude\nDisallow: /search\n"


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.asked.append(self.path)
        self.server.agents.add(self.headers["User-Agent"])
        status, body, head = self.server.pages.get(self.path, (404, "no", {}))
        self.send_response(status)
        for k, v in {"Content-Type": "text/html; charset=utf-8", **head}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.clock, self.slept = 1_800_000_000.0, []
        self.site = self.serve({"/robots.txt": (200, ROBOTS, {}), "/a": (200, "<title>Page  A</title><script>x()</script><p>Hello</p>", {})})
        self.loader = self.new()

    def new(self, **kw):
        return fetch.Loader(self.state / "pages", now=lambda: self.clock, sleep=self.pass_time, **kw)

    def pass_time(self, seconds):
        self.slept.append(seconds)
        self.clock += seconds

    def serve(self, pages, tls=None):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        server.pages, server.asked, server.agents = pages, [], set()
        if tls:
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        server.at = f"http{'s' if tls else ''}://127.0.0.1:{server.server_port}"
        return server

    def load(self, path, **kw):
        return self.loader.load(self.site.at + path, **kw)

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = fetch.main(list(argv), {"UML_STATE": str(self.state), "UML_RUN": "me-1"}, self.loader)
        return code, out.getvalue()


class Saved(Case):
    def test_a_page_of_json_is_saved_as_the_site_gave_it(self):
        """Its service record had the same name and replaced it, and the answer was still "ok"."""
        body = '{"videos": [1, 2, 3]}'
        self.site.pages["/api"] = (200, body, {"Content-Type": "application/json"})
        for page in (self.load("/api"), self.load("/api")):
            self.assertEqual((page["result"], Path(page["file"]).read_text()), ("ok", body))
        self.assertTrue(page["cached"])
        self.assertIn(body, self.run_main("--text", self.site.at + "/api")[1])

    def test_the_old_go_with_their_records(self):
        self.site.pages["/api"] = (200, "{}", {"Content-Type": "application/json"})
        self.load("/api")
        files = list((self.state / "pages").iterdir())
        self.assertGreaterEqual(len(files), 4)  # the page, its record, the rules, the turn of the site
        for path in files:
            os.utime(path, (1, 1))
        self.new()
        self.assertEqual(list((self.state / "pages").iterdir()), [])


class RobotsFirst(Case):
    def test_a_closed_path_is_not_requested(self):
        for path in ("/search?q=x", "/search", "/%73earch", "/a/../search", "/docs/price.pdf", "/not-for-claude"):
            page = self.load(path)
            self.assertEqual(page["result"], "forbidden", path)
            self.assertIn("Disallow", page["why"])
        self.assertEqual(self.site.asked, ["/robots.txt"])

    def test_rules_are_read_before_the_page_and_once(self):
        self.assertEqual([self.load(p)["result"] for p in ("/a", "/b")], ["ok", "not found"])
        self.assertEqual(self.site.asked, ["/robots.txt", "/a", "/b"])
        self.assertEqual(self.site.agents, {fetch.SIGNATURE})

    def test_a_redirect_asks_the_rules_of_the_next_site(self):
        other = self.serve({"/robots.txt": (200, "User-agent: *\nDisallow: /", {})})
        self.site.pages["/go"] = (302, "", {"Location": other.at + "/x"})
        self.site.pages["/in"] = (302, "", {"Location": "/search"})
        self.assertEqual([self.load(p)["result"] for p in ("/go", "/in")], ["forbidden", "forbidden"])
        self.assertEqual((other.asked, "/search" in self.site.asked), (["/robots.txt"], False))

    def test_a_site_without_rules_is_open_and_with_broken_ones_is_not(self):
        for status, result in ((404, "ok"), (503, "site error"), (403, "refused")):
            site = self.serve({"/robots.txt": (status, "", {}), "/a": (200, "x", {})})
            self.assertEqual(self.loader.load(site.at + "/a")["result"], result, status)
            self.assertEqual("/a" in site.asked, result == "ok", status)


class NoConnection(Case):
    def test_nobody_answers(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        page = self.loader.load(f"http://127.0.0.1:{port}/a")
        self.assertEqual(page["result"], "no connection")
        self.assertIn("robots.txt was not read", page["why"])

    @unittest.skipUnless(shutil.which("openssl"), "no openssl")
    def test_a_certificate(self):
        cert, key = self.state / "c.pem", self.state / "k.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "2", "-subj", "/CN=127.0.0.1",
                        "-addext", "subjectAltName=IP:127.0.0.1"], check=True, capture_output=True)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        site = self.serve({"/a": (200, "x", {})}, tls)
        page = self.loader.load(site.at + "/a")
        self.assertEqual(page["result"], "no connection")
        self.assertIn("certificate", page["why"])
        with mock.patch.dict(os.environ):  # Python has none of its own, the system has: the case of 26.12
            os.environ.pop("SSL_CERT_FILE", None)
            with mock.patch.object(fetch, "CERTIFICATES", ("/nonexistent", str(cert))):
                self.loader = self.new()
        self.assertEqual(self.loader.load(site.at + "/a")["result"], "ok")

    def test_it_is_not_remembered(self):
        with mock.patch.object(self.loader.opener, "open", side_effect=TimeoutError("timed out")):
            self.assertEqual(self.load("/a")["result"], "no connection")
        self.assertEqual(self.load("/a")["result"], "ok")


class Refusals(Case):
    def test_a_refusal_is_asked_once(self):
        self.site.pages["/no"] = (403, "", {})
        self.assertEqual([self.load("/no")["result"], self.load("/no")["result"], self.load("/no", fresh=True)["result"]], ["refused"] * 3)
        self.assertEqual(self.site.asked.count("/no"), 1)

    def test_too_many_requests_close_the_whole_site_for_a_time(self):
        self.site.pages["/many"] = (429, "", {"Retry-After": "900"})
        self.assertEqual([self.load("/many")["result"], self.load("/a")["result"]], ["refused", "refused"])
        self.assertNotIn("/a", self.site.asked)
        self.clock += 901
        self.assertEqual(self.load("/a")["result"], "ok")


class Manners(Case):
    def test_a_pause_between_requests_to_one_site(self):
        with mock.patch.object(fetch, "is_local", lambda host: False):
            self.load("/a")
            self.assertEqual(self.slept, [fetch.PAUSE])  # after robots.txt
            self.loader = self.new()  # another process
            self.load("/b")
        self.assertEqual(self.slept, [fetch.PAUSE] * 2)

    def test_the_pause_a_site_asks_for(self):
        self.site.pages["/robots.txt"] = (200, "User-agent: *\nCrawl-delay: 7", {})
        self.assertEqual((self.load("/a")["result"], self.slept), ("ok", [7]))
        slow = self.serve({"/robots.txt": (200, "User-agent: *\nCrawl-delay: 100", {}), "/a": (200, "x", {})})
        self.assertEqual(self.loader.load(slow.at + "/a")["result"], "later")
        self.clock += 100
        self.assertEqual(self.loader.load(slow.at + "/a")["result"], "ok")

    def test_a_page_is_kept_for_an_hour(self):
        self.load("/a")
        self.assertTrue(self.load("/a")["cached"])
        self.load("/a", fresh=True)
        self.clock += fetch.CACHE + 1
        self.load("/a")
        self.assertEqual(self.site.asked.count("/a"), 3)

    def test_the_outside_does_not_lead_into_this_network(self):
        self.site.pages["/in"] = (302, "", {"Location": self.site.at.replace("127.0.0.1", "localhost") + "/a"})
        with mock.patch.object(fetch, "is_local", lambda host: host == "localhost"):
            self.assertIn("local address", self.load("/in")["why"])
        self.assertNotIn("/a", self.site.asked)

    def test_wrong_addresses(self):
        for url in ("ftp://a.example/x", "https://me:key@a.example/", "file:///etc/passwd", "https://"):
            self.assertEqual(self.loader.load(url)["result"], "bad address", url)


class Sources(Case):
    def test_every_result_is_written_down_at_once(self):
        code, out = self.run_main("--text", self.site.at + "/a", self.site.at + "/search")
        self.run_main(self.site.at + "/a")  # from the cache: not a second line
        self.run_main("--found", "prices, read with the web tool", "https://shop.example/p")
        self.assertEqual(code, 1)
        self.assertIn("Hello", out)
        self.assertNotIn("x()", out)
        text = (self.state / "reports/me-1-sources.md").read_text()
        lines = [x for x in text.splitlines() if x.startswith("- ")]
        self.assertEqual(len(lines), 3, text)
        for one, words in zip(lines, (f"ok (200) · {self.site.at}/a — Page A", f"· {self.site.at}/search", "found (not loaded) · https://shop.example/p — prices")):
            self.assertRegex(one, r"^- \d{4}-\d\d-\d\d \d\d:\d\d · ")
            self.assertIn(words, one)
        self.assertIn("forbidden", lines[1])


class RulesTests(unittest.TestCase):
    def test_which_rule_counts(self):
        rules = fetch.Rules("\ufeffUser-Agent: Other\nUser-agent: page-reader/2.0 # us\nDisallow: /p\nAllow: /p/open\nDisallow:\nDisallow: /*?s=\nDisallow: /end$\n\nUser-agent: *\nDisallow: /")
        for path, shut in (("/p/x", True), ("/p/open/1", False), ("/", False), ("/x?s=1", True), ("/end", True), ("/ending", False), ("/robots.txt", False)):
            self.assertEqual(bool(rules.forbids("https://a.example" + path, ("page-reader",))), shut, path)
        self.assertTrue(rules.forbids("https://a.example/x", ("page-reader", "claude-user")))  # the second name falls under *
        self.assertIsNone(fetch.Rules("<html>not rules: at all</html>").forbids("https://a.example/x", fetch.NAMES))

    def test_a_row_of_stars_does_not_hang(self):
        self.assertFalse(fetch.Rules("User-agent: *\nDisallow: /" + "*a" * 200 + "$").forbids("https://a.example/" + "a" * 150 + "b", fetch.NAMES))


if __name__ == "__main__":
    unittest.main()
