"""own-work-guard: the dispatcher hands a task over after a quick look, not after minutes of its own work."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase, copy_hub, side_by_side  # noqa: E402

D = "/state/core/tools/dispatch/dispatch"


class OwnWorkGuardTests(HookCase):
    hook = "own-work-guard.py"

    def setUp(self):
        super().setUp()
        self.mine, self.shop = self.tmp / "mine", self.tmp / "code/shop"
        for folder in (self.mine / "docs", self.mine / "projects/shop/docs", self.shop / "docs", self.state / "reports"):
            folder.mkdir(parents=True)
        for path in (self.mine / "rules.md", self.mine / "docs/backlog.md", self.mine / "docs/probe.md", self.mine / "projects/shop/PROJECT.md",
                     self.shop / "README.md", self.shop / "PROJECT.md", self.state / "reports/shop-1.md", self.shop / "docs/a.md"):
            path.write_text("x\n")
        hub = copy_hub(self.tmp / "core")
        (hub / "engine.json").write_text(json.dumps({"home": str(self.mine)}))
        (hub / "hub.json").write_text(json.dumps({"name": "demo", "copies": str(self.tmp / "agent-copies")}))
        self.folder = hub / ".claude/hooks"
        self.chat = self.tmp / "chat.jsonl"
        self.says("m1")

    def says(self, message: str) -> None:
        with open(self.chat, "a") as f:
            f.write(json.dumps({"type": "user", "promptId": message, "message": {"content": 'quoted "promptId":"no"'}}) + "\n")

    def ask(self, tool: str, role=None, session="D", cwd=None, extra=None, **inp):
        return self.call({"tool_name": tool, "tool_input": inp, "transcript_path": str(self.chat), "cwd": str(cwd or self.mine), **(extra or {})}, role, session)

    def line(self, command: str, **kw):
        return self.ask("Bash", command=command, **kw)

    def test_the_real_case_of_24_december(self):
        """The person gave a task; the dispatcher searched, read another chat, asked the web and wrote documents, the agent started last."""
        self.assertIsNone(self.line(f"D={D}; $D recover; echo ----; $D status; echo ----; $D inbox"))
        self.assertIsNone(self.line(f"ls -laR {self.shop} | head -60; find {self.tmp} -name '*.md' -mmin -240 2>/dev/null | head"))
        self.assertIsNotNone(self.line(f"cd {self.shop}; grep -rniE 'price|paint' . --include='*.md' | cut -c1-320 | head -50"))
        refused = (("Bash", {"command": f"sed -n 1,90p {self.shop}/README.md"}), ("Read", {"file_path": str(self.shop / "README.md")}),
                   ("Bash", {"command": "python3 -I /tmp/read_chat.py ~/.codex/sessions/a.jsonl"}), ("WebSearch", {"query": "limits"}),
                   ("WebFetch", {"url": "https://shop.example"}), ("Grep", {"pattern": "x", "path": str(self.shop)}), ("Glob", {"pattern": "**/*.md"}),
                   ("Write", {"file_path": str(self.mine / "docs/probe.md")}), ("Bash", {"command": f"cd {self.mine}; python3 - <<'E'\nopen('docs/probe.md','w')\nE\ngit commit -qam x"}))
        for (tool, inp), why in zip(refused, side_by_side(lambda c: self.ask(c[0], **c[1]), refused)):
            self.assertIn("Hand it over now", why or "", (tool, inp))
        self.assertIsNone(self.line(f"D={D}\n$D request \"the words\"\ncat > /tmp/task.md <<'E'\n# Task `find it`\nE\nN=$($D request list | head -1)\n"
                                    "$D start --project shop --title \"T\" --task-file /tmp/task.md --role lead --request $N"), "the way on is open")

    def spend(self):
        self.assertIsNone(self.line("curl https://shop.example/ ; curl https://shop.example/"))

    def test_reading_joined_to_a_dispatch_command_is_counted(self):
        """Real calls that passed as one call or as none."""
        page = self.state / "page"
        page.mkdir()
        for name in ("key.json", "labels.json", "words.json"):
            (page / name).write_text("{}")
        for n in range(3):
            (self.shop / f"docs/{n}.md").write_text("x\n")
        for command in (f"D={D}; $D request \"words\"; cd {self.state}; ls; grep -l x page/*.json",
                        f"D={D}; $D backlog; echo; cd {self.shop}; sed -n '/a/,/b/p' docs/0.md | head -40; python3 tools/prices.py list; ls docs",
                        f"ls -la {page}; cat {page}/*.json | head -c 9000; cat {self.mine}/docs/backlog.md",
                        f"{D} status && cat {self.shop}/docs/0.md {self.shop}/docs/1.md {self.shop}/docs/2.md",
                        f"{D} status; cat {self.shop}/docs/{{0,1,2}}.md",
                        f"for f in 0 1 2; do head -c 12000 \"{self.shop}/docs/$f.md\"; done; {D} inbox",
                        f"{D} send shop-1 \"$(cat {self.shop}/docs/*.md)\""):
            self.assertIn("Hand it over now", self.line(command) or "", command)
        self.spend()
        for command in (f"{D} status; ls {page}", f"{D} status; cat {page}/words.json", f"{D} inbox; head -5 < {self.shop}/README.md",
                        f"{D} inbox; cat $UNKNOWN", f"{D} status; git -C {self.shop} log -p -1", f"echo \"$(<{self.shop}/README.md)\"",
                        f"git -C {self.shop} log -U5", f"git -C {self.shop} diff --stat -p", f"git -C {self.shop} show HEAD", f"grep x {self.shop}/README.md"):
            self.assertIn("Hand it over now", self.line(command) or "", command)

    def test_every_tool_that_looks_is_counted(self):
        self.spend()
        self.assertIsNotNone(self.ask("mcp__claude-artifacts__read_artifact", slug="x"))
        for tool in ("mcp__ccd_turn__update_plan", "ToolSearch", "Skill"):
            self.assertIsNone(self.ask(tool), tool)

    def test_publishing_the_board_is_dispatching_and_another_file_is_not(self):
        self.spend()
        board, publish = {"as": "index.html", "path": str(self.state / "page/artifact.html")}, "mcp__claude-artifacts__publish_files"
        self.assertIsNone(self.ask(publish, files=[board]))
        self.assertIsNone(self.ask("Read", file_path=board["path"]))
        self.assertIsNone(self.line(f"cat {self.state}/core/tools/dispatch/TAILSCALE.md"))
        for files in ([], "x", [board, {"as": "a", "path": str(self.shop / "README.md")}], [{"as": "a", "path": str(self.state / "page/key.json")}], [{"as": "a"}]):
            self.assertIsNotNone(self.ask(publish, files=files), files)
        self.assertIn("written only by `dispatch`", self.ask("Write", file_path=board["path"]) or "")

    def test_what_only_dispatch_does_is_refused_at_once(self):
        copies = self.tmp / "agent-copies"
        (copies / "shop-1").mkdir(parents=True)
        self.assertIn("starts by itself", self.line(f"{D} watch") or "")
        self.assertIn("written only by `dispatch`", self.line(f"echo '{{}}' > {self.state}/dispatcher.json") or "")
        self.assertIn("written only by `dispatch`", self.ask("Write", file_path=str(self.state / "page/words.json")) or "")
        self.assertIn("dispatch stop", self.line(f"rm -rf {copies}/shop-1") or "")
        self.assertIsNone(self.line(f"{D} stop shop-1; rm -f /tmp/task.md"))
        (self.state / "dispatcher.json").write_text('{"session_id": "D", "program": "codex"}')
        self.assertIsNone(self.line(f"{D} watch --timeout 900"), "Codex may have to wait itself")

    def test_a_subagent_is_refused_at_once(self):
        for tool in ("Agent", "Task"):
            self.assertIn("dispatch start", self.ask(tool, prompt="look", model="opus") or "")

    def test_dispatching_is_not_counted(self):
        self.spend()
        free = (f"cat {self.state}/reports/shop-1.md; cd {self.shop} && git status -sb | head -5; git log --oneline -5", f"cat {self.shop}/PROJECT.md {self.mine}/rules.md",
                f"{D} status --all | grep -E 'shop-(1|2)' | cut -c1-900", f"cd {self.mine} && git add docs/backlog.md && git commit -qm x && git push -q 2>&1 | tail -1",
                f"sed -i '' 's/a/b/' {self.mine}/docs/backlog.md", f"cd {self.mine}; git diff --stat", f"for r in 1; do cat {self.state}/reports/shop-$r.md; done",
                f"T=$(mktemp)\ncat > \"$T\" <<'E'\nx\nE\n{D} start --project shop --title T --task-file \"$T\"; rm -f \"$T\"",
                f"S=$(python3 /state/core/tools/dispatch/workshop.py state); cat $S/reports/shop-1.md $S/reports/shop-1.md $S/status/*.md",
                f"cd {self.mine}; {D} page --json | jq .; {D} status | grep docs; {D} status | grep -v \"projects/\"; {D} status | cut -d / -f 2",
                f"N=$({D} request list | head -1); {D} status | grep \"$N\"", "cp /tmp/x /tmp/y; [[ -f /tmp/x ]] && rm -f /tmp/x; wait", f"python3 {D} status",
                f"cd {self.mine}; mkdir -p projects/new/docs && cp projects/shop/PROJECT.md projects/new/PROJECT.md && git add -A && git commit -qm x",
                f"cd {self.mine}; git branch --show-current; git remote -v; git show --stat; git diff docs/backlog.md",
                f"{D} status | awk '{{print $NF}}'", f"cat > /tmp/t.md <<'E'\n$X `cat a`\nE\n{D} note a --title \"b\" --kind do", "python3 /state/core/tools/dispatch/workshop.py state")
        for command, why in zip(free, side_by_side(self.line, free)):
            self.assertIsNone(why, command)
        for tool, path in (("Read", self.shop / "PROJECT.md"), ("Edit", self.mine / "rules.md"), ("Edit", self.mine / "projects/shop/docs/backlog.md"), ("Write", "/tmp/task.md")):
            self.assertIsNone(self.ask(tool, file_path=str(path)), path)
        for command in (f"ls {self.shop}", f"cat {self.shop}/docs/*.md", f"grep -rn x", f"cat {self.mine}/rules.md > {self.mine}/docs/probe.md", f"git -C {self.shop} show HEAD", "ls"):
            self.assertIsNotNone(self.line(command, cwd=self.shop), command)

    def test_a_new_message_gives_a_new_count(self):
        look = f"ls {self.shop}"
        self.assertEqual([bool(self.line(look)) for _ in range(3)], [False, False, True])
        self.says("m2")
        self.assertEqual([bool(self.line(look)) for _ in range(3)], [False, False, True])
        self.assertEqual((self.state / "own-work").read_text().split(), ["m2", "m2"])

    def test_calls_side_by_side_are_all_counted(self):
        self.assertEqual(sum(not why for why in side_by_side(self.line, [f"ls {self.shop}"] * 8)), 2)

    def test_codex_and_a_chat_without_marks(self):
        self.chat.write_text('{"type":"turn_context","payload":{"turn_id":"t-1"}}\n')
        self.assertEqual([bool(self.line("curl x")) for _ in range(3)], [False, False, True])
        self.chat.write_text("{}\n")
        self.assertIsNone(self.line("curl x"))

    def test_others_pass(self):
        for _ in range(3):
            self.assertIsNone(self.line("curl x", session="S"))
            self.assertIsNone(self.line("curl x", role="lead"))
            self.assertIsNone(self.line("curl x", extra={"agent_id": "a1"}))
        self.assertIsNone(self.ask("Agent", session="S", prompt="x"))
        self.assert_fails_closed()


if __name__ == "__main__":
    unittest.main()
