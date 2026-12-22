import unittest

import hello


class HelloTests(unittest.TestCase):
    def test_greet(self):
        self.assertEqual(hello.greet("Ann"), "Hello, Ann!")
        self.assertEqual(hello.greet(" "), "Hello, world!")


if __name__ == "__main__":
    unittest.main()
