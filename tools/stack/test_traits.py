"""traits.py: stack.json is read whole or refused; the real ones are valid."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import traits  # noqa: E402


class TraitsTests(unittest.TestCase):
    def test_missing_keys_become_empty(self):
        self.assertEqual(traits.parse("s", '{"marker": "S", "cache": ["C"]}'), {"marker": "S", "generated": [], "cache": ["C"], "junk": []})

    def test_damage_is_named(self):
        bad = ("{", "[]", "{}", {"marker": ""}, {"marker": "S", "x": 1}, {"marker": "S", "cache": "C"}, {"marker": "S", "generated": ["a/b"]},
               {"marker": "S", "junk": [{"glob": "x"}]}, {"marker": "S", "note": {"file": "x"}}, {"marker": "S", "note": {"file": "../x", "text": "t"}},
               *({"marker": "S", "note": {"file": name, "text": "t"}} for name in ("", ".", "..", 5)))
        for text in bad:
            with self.subTest(text=text), self.assertRaisesRegex(traits.Damaged, "^stacks/s"):
                traits.parse("stacks/s", text if isinstance(text, str) else json.dumps(text))

    def test_real_ones_are_valid(self):
        traits.on_disk(Path(__file__).resolve().parents[2])


if __name__ == "__main__":
    unittest.main()
