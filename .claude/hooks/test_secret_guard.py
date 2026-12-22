"""secret-guard.py: a key does not get into a file; a stand-in, a name and a removal do. Keys are glued here from halves."""
import json
import unittest

from hook_testkit import HookCase, copy_hub

X = "aB3" * 14
KEYS = ("AKIA" + "ABCDEFGH23456789", "ASIA" + "ABCDEFGH23456789", "AIza" + X[:34] + "-", "ghp" + "_" + X[:36], "ghs" + "_" + X[:40],
        "github" + "_pat_" + X[:40], "sk" + "-" + X[:20], "sk" + "-ant-" + X[:30], "sk" + "-proj-" + X[:30], "xox" + "b-" + X[:12],
        "xapp" + "-1-" + X[:12], "sk" + "_live_" + X[:24], "glpat" + "-" + X[:20], "npm" + "_" + X[:36], "hf" + "_" + X[:34],
        "123456789" + ":AA" + X[:33], "eyJ" + X[:12] + ".eyJ" + X[:12] + "." + X[:12],
        *(f"-----BEGIN {k}PRIVATE" + " KEY-----" for k in ("", "RSA ", "EC ", "OPENSSH ", "DSA ", "ENCRYPTED ")))
V = "hunt" + "er2-x9"
NAMED = (f"password = {V}", f"PASSWD={V}", f"api_key: '{V}'", f"apiKey:{V}", f"client-secret = \"{V}\"", f"keystorePass={V}",
         f'"password": "{V}"', f"DB_PASSWORD={V}", f'dbPassword = "{V}"', f'password: str = "{V}"', f"secret := '{V}'", f"'secret' => '{V}'",
         f"passphrase: {V}", f"postgres://admin:{V}@db.example.com/x", "password = " + "kennwört12345",
         f"password = changeme; password = {V}", "password = example" + V, "secret = todoist" + V,
         f'password = os.getenv("DB_PASSWORD", "{V}")', f'password = os.environ.get("X", default="{V}")', f'const secret = process.env.SECRET || "{V}"',
         f'password: process.env.P ?? "{V}"', f'"password": os.environ["P"] or "{V}"', "AWS_SECRET_ACCESS_KEY=" + X[:40],
         f'password = process.env.P ? process.env.P : "{V}"', f'password = os.environ.get("A", None) or "{V}"', f'password = os.environ["A"] if x else "{V}"')
FINE = ("api_key = \"<token>\"", "password = ********", "password=$DB_PASSWORD", "password = ${PASSWORD}", "secret: xxxxxxxx", "api_key = your-api-key",
        "password = changeme", "password = " + "getPassword()",
        "secret: process.env.SECRET,",
        "secret = os.environ[\"SECRET\"]", "password = 42",
        '"password": "Passwort"', '"forgotPassword": "Forgot password?"', "db_password=self.password", "skip-this-long-class-name-in-css", "value = 42",
        "postgres://admin:<password>@db/x", "password: changeme123", "api_key: your-key-1234", "password: placeholder1",
        '{"password": os.getenv("P"), "username": "some-user-1"}', 'password = os.getenv("P", "changeme")',
        'connect(password=os.getenv("DB_PASSWORD"), host=os.getenv("DB_HOST", "localhost"))', 'apiKey: process.env.K || "", url: process.env.U || "http://localhost"', "-----BEGIN PUBLIC KEY-----", "eyJhbGciOi.short.x")


class SecretGuardTests(HookCase):
    hook = "secret-guard.py"

    def ask(self, text, tool="Write", role=None):
        inp = {"Write": {"content": text}, "Edit": {"old_string": "a", "new_string": text}, "MultiEdit": {"edits": [None, {"new_string": text}]},
               "NotebookEdit": {"new_source": text}, "apply_patch": {"command": f"*** Update File: a\n+{text}"}}[tool]
        return self.call({"tool_name": tool, "tool_input": inp}, role)

    def test_keys_and_named_values(self):
        for text in (*KEYS, *NAMED):
            with self.subTest(text=text):
                self.assertIn("looks like a secret", self.ask(f"a\n  {text}\n") or "")

    def test_stand_ins_and_code_pass(self):
        for text in FINE:
            with self.subTest(text=text):
                self.assertIsNone(self.ask(text))

    def test_every_writing_tool(self):
        for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit", "apply_patch"):
            self.assertIsNotNone(self.ask(KEYS[0], tool), tool)

    def test_a_secret_can_be_removed(self):
        self.assertIsNone(self.call({"tool_name": "Edit", "tool_input": {"old_string": KEYS[0], "new_string": "x"}}))
        self.assertIsNone(self.call({"tool_name": "apply_patch", "tool_input": {"command": f"-{KEYS[0]}\n {KEYS[0]}\n+x"}}))

    def test_message_names_the_place_and_hides_the_value(self):
        why = self.ask("a\nb\n" + KEYS[0])
        self.assertIn("line 3: AWS key (AKIA…)", why)
        self.assertNotIn(KEYS[0], why)
        self.assertIn("and 2 more", self.ask("\n".join([KEYS[0]] * 12)))

    def test_allow_file(self):
        self.folder = copy_hub(self.tmp / "hub") / ".claude/hooks"
        allow = self.folder / "secret-guard.allow"
        allow.unlink()
        self.assertIsNotNone(self.ask(f"demo {KEYS[0]}"))
        allow.write_text("# example\n\n^demo \n")
        self.assertIsNone(self.ask(f"demo {KEYS[0]}"))
        self.assertIsNotNone(self.ask(f"real {KEYS[0]}"))
        allow.write_bytes(b"(\n\xff\n^demo \n")  # a broken line does not switch the guard off
        self.assertIsNotNone(self.ask(f"real {KEYS[0]}"))
        self.assertIn("skipped", self.stderr)
        self.assertIsNone(self.ask(f"demo {KEYS[0]}"))

    def test_broken_letter_does_not_lift_the_denial(self):
        self.assertIsNotNone(self.ask("password = \ud800" + V))

    def test_strange_input_passes(self):
        self.assert_fails_closed()
        for inp in ([], None, {"content": 5}, {"edits": 5}, {"edits": [1]}):
            for tool in ("Write", "MultiEdit", "apply_patch", "Read"):
                self.assertIsNone(self.call({}, raw=json.dumps({"tool_name": tool, "tool_input": inp})))
        self.assertIsNone(self.call({}, raw="null"))


if __name__ == "__main__":
    unittest.main()
