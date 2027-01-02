"""A backlog item whose date has passed is named by `dispatch backlog` and stands on the page."""
import datetime as dt
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backlog  # noqa: E402
import dispatch_core as core  # noqa: E402
import due  # noqa: E402
import live_page  # noqa: E402
import test_dispatch as td  # noqa: E402

TODAY = dt.date(2027, 1, 2)
NOW = dt.datetime(2027, 1, 2, 12).timestamp()
TEXT = """# Ponies
## Next

- **Feed the pony.** due: 2027-01-01
- Today's count, due: 2027-01-02
- Tomorrow's count, due: 2027-01-03
- **Stable:** count the buckets
    of the week.
    - nested

    **due:** 2026-12-31
- On 2026-12-20 the gate fell; it was the wind: 2026-12-21.
- Not a day, due: 2026-13-45

```
- an example, due: 2026-01-01
```
"""


class TestDue(unittest.TestCase):
    def test_yesterday_has_passed_today_and_a_story_have_not(self):
        self.assertEqual(due.passed(TEXT, TODAY), [("Stable: count the buckets of the week", dt.date(2026, 12, 31)), ("Feed the pony", dt.date(2027, 1, 1))])
        self.assertEqual(due.passed("", TODAY), [])


class TestShown(td.Base):
    def setUp(self):
        super().setUp()
        due.known.clear()
        self.file = self.hub / "projects/demo-a/docs/backlog.md"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(TEXT)
        patch = mock.patch.object(core, "HUB", self.hub)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_page_has_it_and_does_not_read_every_time(self):
        seen = live_page.view(self.paths, {}, NOW)["overdue"]
        self.assertEqual(seen[0], {"project": "demo-a", "title": "Stable: count the buckets of the week", "due": "2026-12-31"})
        self.assertEqual(len(seen), 2)
        with mock.patch.object(backlog, "read", side_effect=AssertionError("read again")):
            self.assertEqual(live_page.view(self.paths, {}, NOW)["overdue"], seen)
        self.assertEqual(len(live_page.view(self.paths, {}, NOW + 86400)["overdue"]), 3, "the next day")
        page = live_page.PAGE.read_text()
        self.assertIn("data.overdue", page)
        self.assertIn("overdue", live_page.ENGLISH.read_text())

    def test_the_command_names_it(self):
        out = "\n".join(backlog.lines("demo-a", TEXT, today=TODAY))
        self.assertIn("The date has passed: 2\n  - 2026-12-31 · Stable: count the buckets of the week", out)


if __name__ == "__main__":
    unittest.main()
