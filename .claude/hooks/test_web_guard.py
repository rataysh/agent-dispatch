"""web-guard: a researcher does not load outside pages with curl; local addresses, other tools and other roles are not its business."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase, HOOKS, side_by_side  # noqa: E402

OUTSIDE = ["curl https://a.example/x", "curl -sSLo /tmp/x a.example", "curl -s --max-time 5 a.example/robots.txt && echo ok", "wget -q https://a.example/", "wget -O- a.example",
           "curl http://localhost:3000/ https://a.example/", "curl http://127.0.0.1.a.example/", "curl http://localhost@a.example/", "curl --url https://a.example", "curl --url=a.example",
           "U=https://a.example/; curl $U/x", 'for u in a b; do curl "https://$u.example"; done', "curl $URL", "echo https://a.example | xargs curl -s", "curl -K list.txt", "wget -i list.txt http://localhost/",
           "sh -c 'curl https://a.example'", "x=$(curl -s https://a.example)", "python3 -c \"import subprocess; subprocess.run(['curl', 'https://a.example'])\"", "timeout 9 /usr/bin/curl https://a.example",
           "http GET https://a.example", "curl --silent a.example"]
OPEN = ["curl http://localhost:3000/a", "curl -s localhost:8080", "curl -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/x 2>&1", "curl -H 'Host: a.example' http://[::1]:80/", "P=81; curl http://localhost:$P/",
        "curl -X POST -d 'u=https://a.example' http://" "10.0.0.2/", "curl --max-time 5 http://localhost/", "wget -qO- http://localhost:1/", "curl --version", "grep -rn 'curl https://a.example' docs", "echo curl https://a.example",
        "git clone https://a.example/r.git", 'python3 "$UML_HUB/tools/fetch/fetch.py" https://a.example/', "chrome --headless --no-sandbox --screenshot http://localhost:3000/", "curl file:///tmp/a"]


class WebGuardTests(HookCase):
    hook = "web-guard.py"

    def test_outside_is_refused_and_the_command_is_named(self):
        for cmd, said in zip(OUTSIDE, side_by_side(lambda c: self.bash(c, "research"), OUTSIDE)):
            self.assertIn("tools/fetch/fetch.py", said or "", cmd)

    def test_local_and_other_commands_pass(self):
        for cmd, said in zip(OPEN, side_by_side(lambda c: self.bash(c, "research"), OPEN)):
            self.assertIsNone(said, cmd)

    def test_monitor_is_bash_and_the_web_tools_are_open(self):
        self.assertIn("web-guard", self.call({"tool_name": "Monitor", "tool_input": {"command": OUTSIDE[0]}}, "research") or "")
        for tool, inp in (("WebFetch", {"url": "https://a.example"}), ("WebSearch", {"query": "curl https://a.example"})):
            self.assertIsNone(self.call({"tool_name": tool, "tool_input": inp}, "research"))

    def test_only_a_researcher(self):
        for role, session in (("lead", "S"), ("worker", "S"), (None, "S"), (None, "D")):  # D is the dispatcher's chat
            self.assertIsNone(self.bash(OUTSIDE[0], role, session=session), role)

    def test_a_broken_call_is_refused(self):
        self.assertIn("the guard failed", self.call({}, "research", raw="{"))

    def test_it_is_connected_and_the_loaded_pages_are_open(self):
        rows = json.loads((HOOKS.parents[1] / "tools/dispatch/agent-settings.json").read_text())["hooks"]["PreToolUse"]
        self.assertEqual([r["matcher"] for r in rows if "web-guard.py" in json.dumps(r)], ["Bash|Monitor"])
        self.hook = "read-guard.py"
        (self.state / "pages").mkdir()
        self.assertIsNone(self.bash(f"grep -n price {self.state}/pages/page-1.html; cat {self.state}/reports/me-1-sources.md", "research", UML_RUN="me-1"))
        self.assertIn("read-guard", self.bash(f"cat {self.state}/reports/other-1-sources.md", "research", UML_RUN="me-1") or "")


if __name__ == "__main__":
    unittest.main()
