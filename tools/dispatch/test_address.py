"""An address of a git server with a password or a token in it: it is not written down and not shown."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import address  # noqa: E402
import repos  # noqa: E402

KEYED = ("https://user:FAKE@server.example/site", "https://FAKE@server.example/site.git", "http://:FAKE@server.example:8080/x", "ssh://git:FAKE@server.example/x",
         "git://user:FA/KE@server.example/site", "https://server.example/site?private_token=FAKE", "HTTPS://user:FAKE@server.example/site",
         "ext::https://user:FAKE@server.example/site", "git://user:FA'KE@server.example/site", "https://user:FA@KE@server.example/site",
         "https://server.example/site?access=FAKE", "https://server.example/site?x=1&anything=FAKE", "https://server.example/site?FAKE", "https://server.example/site#k=FAKE",
         "https://server.example/site;access=FAKE", "https://server.example/access=FAKE/site", "https://server.example/site?a='FAKE", "https://server.example/-/merge_requests/new?access=FAKE")
PLAIN = ("https://git.example/me/toys.git", "git@github.com:me/toys.git", "ssh://git@git.example:22/me/toys.git", "git://[::1]:9418/x", "/srv/git/toys.git", "../toys", "file:///srv/x", "u")


class TestAddress(unittest.TestCase):
    def test_a_key_is_found_and_not_shown(self):
        for url in KEYED:
            with self.subTest(url=url):
                for said in (address.refusal(url), address.hide(f"fatal: unable to access '{url}/': error")):
                    self.assertTrue(said)
                    for piece in ("FA'", "FA/", "FA@", "FAKE", "user:"):
                        self.assertNotIn(piece, said)
                self.assertNotIn("server.example", address.refusal(url), "a refusal does not show the address at all")
        for url in PLAIN:
            self.assertEqual((address.refusal(url), address.hide(url)), ("", url))

    def test_a_link_to_a_merge_request_stays_whole(self):
        link = "https://gitlab.example/me/x/-/merge_requests/new?merge_request%5Bsource_branch%5D=wt%2Fa"
        self.assertEqual(address.hide(f"remote: {link}"), f"remote: {link}")
        self.assertEqual(address.hide("see https://docs.example/a?b=1."), "see https://docs.example/a?***.")

    def test_the_list_with_a_key_is_refused(self):
        text = json.dumps({"repos": {"toys": {"url": KEYED[0]}}, "projects": {"game": {"repo": "toys"}}})
        with self.assertRaisesRegex(repos.Broken, "toys.*holds a password") as said:
            repos.parse(text, Path("/code"))
        self.assertNotIn("FAKE", str(said.exception))
        self.assertTrue(address.refusal_of_list(text) and address.refusal_of_list(text + "broken"))
        self.assertEqual(address.refusal_of_list('{"repos": {"toys": {"url": "https://server.example/x"}}}'), "")


if __name__ == "__main__":
    unittest.main()
