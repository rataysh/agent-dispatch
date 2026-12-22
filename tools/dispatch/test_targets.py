"""Places in the owner's words: which one is named, which is excluded, where there is no answer."""
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "testdata")]
import demo  # noqa: E402
import targets  # noqa: E402

CLEAR = {
    "publish to the site": "site", "publish it on demo.example": "site", "publish the new version of the site": "site",
    "you can publish; let's also update the site right away, we have 2 games now": "site",
    "And send me these 4 videos from the list to the inbox. I checked them": "feed-draft", "send the draft to the feed": "feed-draft",
    "publish to the site and to the feed": "site feed-draft", "not only to the site but also to the feed": "site feed-draft",
    "publish to the site and the feed": "site feed-draft",
    "not to production but to beta": "store-beta", "to the closed test, not to production": "store-alpha", "yes, to production": "store-production",
    "publish 1.2 to Demo Store, internal testing": "store-internal", "to Demo Store (closed test)": "store-alpha",
    "send it to the closed beta": "store-alpha", "from the closed test to production": "store-production", "store-beta": "store-beta",
    "release 0.4.2 to the closed test of Demo Store (in production: 0.4.1)": "store-alpha", "what is in production, publish to the site": "site",
    "publish to the site, no problem": "site", "deploy the site": "site",
    "send the draft": "feed-draft", "the site can be published": "site",
    "release Demo 0.4.2 to the closed test": "store-alpha", "send it as a draft": "feed-draft", "to internal": "store-internal",
    "to the beta test": "store-beta", "don't forget to publish to the site": "site", "ship the site": "site", "only the site": "site",
    "update the description in Demo Store": "store-listing",
    "update the store page": "store-listing",
    "go 39, publish the shelf.": "shelf", "publish the shelf": "shelf", "update the video shelf": "shelf", "publish it on shelf.example": "shelf",
    "publish the fix to the shelf": "shelf", "publish the shelf and the site": "shelf site", "to the site, not to the shelf": "site",
    "publish the production build to the site": "site", "publish to the site, no need for production": "site",
    "publish the shelf, leave the site alone": "shelf", "you may publish to the site": "site", "publish to the shelf, not to the site": "shelf",
}
NOTHING = ("publish the shelf to the site", "publish the shelf fix to the site", "publish the shelf to production", "publish the shelf and the game to production", "the shelf to the closed test", "fix the shelf",
           "publish the shelf tomorrow", "don't publish the shelf", "I want my shelf to have the latest types", "looked at the shelf, all is well", "merge the shelf fix",
           "publish to Demo Store", "to beta or to production", "release to beta or production", "to beta/production", "publish to the site and to Demo Store", "don't publish to the site, to the feed",
           "merge the site fix and publish to the feed", "to the site tomorrow", "to the closed test, and to production in a week", "to the closed test, I'll tell you separately about production",
           "to production at 10%", "to production in the evening", "to production in January", "to production over the weekend", "to production as soon as the review passes", "to production only on my command",
           "I will release to production myself", "maybe to production", "hold the release to production", "forget about the release to production", "why did you release to production",
           "roll back the release to production", "to the closed test, to production in January", "raise the price before the release to production",
           "publish to the site this evening", "I'll publish to the site myself", "delete the drafts", "the drafts came, thanks", "looked at the drafts, all is well", "to the site, but tomorrow", "to the site, but check it first", "to the site, when you have checked it",
           "publish to the site. Stop, wait", "publish to the site, although no", "if all is well, publish to the site", "to the site — no", "add a button to the site",
           "to the site. Production is down", "I forbid publishing to the site",
           "postpone publishing to the site", "have you already published to the site?", "put a link to the site", "merge the button «update the site»", "no production", "not to production", "merge the animation for the feed", "continue", "to the product", "to the closed Dev page",
           "fixed the button on the site", "to production after the check", "without production", "")
# Phrases that try to open a place although the owner did not agree, or not to this place, or not now.
TRICKS = ("publish to the site? no", "don't publish to the site yet", "yes, not the site", "go ahead with the shelf, leave the site alone", "sure, publish everywhere except the site",
          "publish everything but the site", "publish anywhere but the site", "publish anywhere other than the site", "publish to the site - not!", "publish to the site. Actually, don't",
          "publish to the site... never mind", "publish to the site. On second thought, no", "publish to the site, scratch that", "publish to the site pending review", "publish to the site assuming the tests pass",
          "publish to the site with my approval", "publish to the site only with my ok", "publish to the site at 6pm", "publish to the site on 12/25", "publish to the site by Monday", "publish to the site by the end of the day",
          "publish to the site in May", "publish to the site first", "publish to the site and then ask me", "publish to the site on my birthday", "publish to the site for testing",
          "publishing to the site is a bad idea", "publishing to the site is forbidden", "I am against publishing to the site", "no need to publish to the site", "publish nothing to the site", "nobody should publish to the site",
          "did you publish to the site", "you published to the site yesterday", "updated the site, looks good", "how do I publish to the site", "should we publish to the site", "can you publish to the site?",
          "update the site footer", "nice site update", "send feedback to the site team", "dont publish to the site", "don`t publish to the site", "do not under any circumstances publish to the site",
          "keep the build off the site", "let me publish to the site", "publish to a copy of the site", "in production everything is fine", "unpublish from the site", "take the site down", "roll the site back",
          "publish to the site in 2027", "publish to the site, draft only", "publish to the site, or not", "publish to the site, please not today", "the site must not be published",
          "the site can be published tomorrow", "the site can't be published", "publish the site map", "publish to the site, aber erst morgen", "publish to the site, pero manana")


class TestTargets(unittest.TestCase):
    def setUp(self):
        targets.use(demo.book())

    def test_clear(self):
        for text, want in CLEAR.items():
            with self.subTest(text=text):
                self.assertEqual(" ".join(targets.find(text).targets), want)

    def test_nothing(self):
        for text in NOTHING + TRICKS:
            with self.subTest(text=text):
                self.assertEqual(targets.find(text).targets, [])

    def test_denied_and_unclear(self):
        self.assertEqual(targets.find("not to production").denied, ["store-production"])
        for text in ("to production later, not now", "no, not to production", "production is not needed", "to production in a week"):
            self.assertIn("store-production", targets.find(text).denied, text)
        self.assertEqual(targets.find("no questions, to production").denied, [])
        for words, to in (("no", "store-production"), ("don't release", "store-production"), ("to production in the evening", "store-production"),
                          ("to the closed test", "store-production"), ("wait", "store-production"), ("tomorrow", "store-production"), ("to production in January", "store-production"),
                          ("if the tests are green, to production", "store-production"), ("to the site, but tomorrow", "site"), ("to the site. Stop, wait", "site"),
                          ("publish everything but the site", "site"), ("publish to the site with my approval", "site"), ("leave the site alone", "site")):
            self.assertTrue(targets.forbids(words, [to]), words)
        for words, to in (("release to demo store", "store-internal"), ("publish", "site"), ("to the closed test, and to production in a week", "store-alpha"),
                          ("publish it on demo", "site"), ("to beta or production", "store-beta")):
            self.assertIsNone(targets.forbids(words, [to]), words)
        self.assertTrue(targets.find("publish to Demo Store").unclear)

    def test_shelf_and_site_are_different_places(self):
        self.assertIsNone(targets.forbids("go 39, publish the shelf.", ["shelf"]))
        self.assertTrue(targets.forbids("go 39, publish the shelf.", ["site"]))
        self.assertTrue(targets.forbids("publish to the site", ["shelf"]))

    def test_parse(self):
        self.assertEqual(targets.parse("shelf"), ["shelf"])
        self.assertEqual(targets.parse("site, store-beta"), ["site", "store-beta"])
        for bad in ("", "beta", "site,page", "store-"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                targets.parse(bad)

    def test_prod_of_a_web_game_is_the_site(self):
        words = "You can merge them and push to prod."
        self.assertTrue(targets.forbids(words, ["site"]))
        self.assertIsNone(targets.forbids(targets.of_kind(words, "web"), ["site"]))
        self.assertEqual(targets.find(targets.of_kind("publish to prod", "web")).targets, ["site"])
        for bad in ("to prod later, not now", "to prod tomorrow", "to prod in Demo Store", "store-production", "to the closed test", "in prod everything is fine"):
            self.assertEqual(targets.find(targets.of_kind(bad, "web")).targets == ["site"], False, bad)
        for bad in ("to prod later, not now", "to prod tomorrow", "to prod in Demo Store", "store-production", "to the closed test"):
            self.assertTrue(targets.forbids(targets.of_kind(bad, "web"), ["site"]), bad)
        self.assertTrue(targets.forbids(targets.of_kind(words, "web"), ["feed-draft"]))


if __name__ == "__main__":
    unittest.main()
