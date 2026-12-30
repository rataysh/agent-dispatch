"""build.py: the plugin is made of the core, nothing extra is in it, the hooks are silent in every chat but the dispatcher's."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402


class PluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name).resolve()
        cls.dest = cls.root / "market"
        cls.plugin = build.build(cls.dest)

    def json(self, rel: str) -> dict:
        return json.loads((self.plugin / rel).read_text())

    def test_composition(self):
        files = {p.relative_to(self.plugin).as_posix() for p in self.plugin.rglob("*") if p.is_file()}
        for rel in ("core/tools/dispatch/engine.py", "core/.claude/hooks/recall.py", "core/CLAUDE.md", "README.md", "LICENSE", "hooks/hook.sh", "skills/off/agents/openai.yaml"):
            self.assertIn(rel, files)
        extra = [f for f in files if re.search(r"(^|/)test|/retro/|prebuilt|english|script-failure|/demo/|/parts/|repos\.json|INSTALL|backlog\.md|hub\.json", f)]
        self.assertEqual(extra, [])

    def test_the_plugin_in_the_repository_is_made_from_these_sources(self):
        self.assertEqual(build.stale(), [], "run tools/plugin/build.py and commit what it changed")

    def test_a_file_git_does_not_have_stops_the_build(self):
        repo = self.root / "repo"
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(build.REPO), str(repo)], check=True)
        for rel in build.listed():
            if (build.REPO / rel).is_file():  # the clone has the last commit, the sources may be newer
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(build.REPO / rel, repo / rel)
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
        (repo / ".git/info/exclude").write_text("*.hidden.py\n")
        with mock.patch.multiple(build, REPO=repo, PARTS=repo / "tools/plugin/parts"):
            build.build(self.root / "again")
            for rel in ("tools/dispatch/new_part.py", "tools/dispatch/new.hidden.py", "tools/plugin/parts/skills/more/SKILL.md.in", ".claude/skills/dispatch/more.md"):
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (repo / rel).write_text("x")
                with self.subTest(rel=rel), self.assertRaisesRegex(build.Refused, f"git does not have {re.escape(rel)}: "):
                    build.build(self.root / "again")
                self.assertTrue((self.root / "again/plugins/agent-dispatch/README.md").is_file(), "the earlier build is not touched")
                (repo / rel).unlink()
            for rel in ("tools/dispatch/test_new.py", "notes.txt", "tools/dispatch/__pycache__/x.pyc"):  # not for the plugin, or named in .gitignore
                (repo / rel).parent.mkdir(exist_ok=True)
                (repo / rel).write_text("x")
            build.build(self.root / "again")

    def test_another_build_needs_another_version(self):
        """Fixes went into dist under the number 0.6.0, already installed; `plugin update` compares the number only and would not bring them."""
        dest, parts = self.root / "shop", self.root / "parts"
        shutil.copytree(build.PARTS, parts)
        manifest, rule = parts / "plugin.json.in", parts / "hooks/hook.sh.in"
        ours = lambda: (dest / "plugins/agent-dispatch/hooks/hook.sh").read_text()  # noqa: E731
        with mock.patch.multiple(build, PARTS=parts, require_all_in_git=lambda core: None), mock.patch("sys.stdout"), mock.patch("sys.stderr") as said:
            self.assertEqual(build.main([str(dest)]), 0)
            self.assertEqual(build.main([str(dest)]), 0, "the same once more is no change")
            before = ours()
            rule.write_text(before + "# a fix\n")
            self.assertEqual(build.main([str(dest)]), 1)
            told = "".join(str(c.args[0]) for c in said.write.call_args_list)
            self.assertIn("raise `version` in tools/plugin/parts/plugin.json.in", told)
            self.assertIn("hooks/hook.sh", told)
            self.assertEqual(ours(), before, "the earlier build is not touched")
            manifest.write_text(re.sub(r'("version": ")[^"]+', r"\g<1>99.0.0", manifest.read_text()))
            self.assertEqual(build.main([str(dest)]), 0)
            self.assertIn("# a fix", ours())

    def test_an_older_catalogue_in_dist_is_named(self):
        """0.7.2 was built here only, and the plugin installed from dist/ went on updating to 0.7.0: nobody was told."""
        repo = self.root / "source"
        self.assertEqual(build.behind(repo), "", "no dist, nothing to say")
        manifest = repo / "dist/plugins/agent-dispatch/.claude-plugin/plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text('{"version": "0.0.1"}')
        said = build.behind(repo)
        self.assertIn("0.0.1", said)
        self.assertIn("build.py dist", said)
        manifest.write_text((build.PARTS / "plugin.json.in").read_text())
        self.assertEqual(build.behind(repo), "")

    def test_every_version_is_in_the_changelog(self):
        version = json.loads((build.PARTS / "plugin.json.in").read_text())["version"]
        self.assertIn(f"\n## {version}\n", (build.REPO / "CHANGELOG.md").read_text())

    def test_documents_link_only_to_what_is_in_the_plugin(self):
        for path in self.plugin.rglob("*.md"):
            for m in build.LINK.finditer(re.sub(r"```.*?```|`[^`]*`", "", path.read_text(), flags=re.S)):
                if not re.match(r"[a-z]+:", m[3]):
                    self.assertTrue((path.parent / m[3]).exists(), f"{path.relative_to(self.plugin)}: {m[3]}")

    def test_the_icon_fits_the_catalogue(self):
        data = (self.plugin / ".claude-plugin/icon.png").read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        width, height = (int.from_bytes(data[i:i + 4], "big") for i in (16, 20))
        self.assertTrue(width == height and 512 <= width <= 2048 and len(data) < 2_000_000, (width, height, len(data)))

    def test_manifests_name_what_is_there(self):
        self.assertEqual(json.loads((self.dest / ".claude-plugin/marketplace.json").read_text())["plugins"][0]["source"], "./plugins/agent-dispatch")
        codex = self.json(".codex-plugin/plugin.json")
        self.assertTrue((self.plugin / codex["hooks"]).is_file())
        self.assertEqual(codex["version"], self.json(".claude-plugin/plugin.json")["version"])

    def test_only_the_person_calls_the_skills(self):
        for path in (self.plugin / "skills").glob("*/SKILL.md"):
            self.assertIn("\ndisable-model-invocation: true\n", path.read_text().split("\n---\n")[0] + "\n", path)

    def test_every_guard_of_the_workshop_chat_is_there_and_codex_has_no_watcher(self):
        chat = (build.REPO / "tools/dispatch/chat-settings.json").read_text()
        ours = json.dumps(self.json("hooks/hooks.json"))
        for name in set(re.findall(r"/([\w-]+-guard)\.py", chat)):
            self.assertIn(name, ours)
            self.assertTrue((self.plugin / f"core/.claude/hooks/{name}.py").is_file(), name)
        self.assertIn("asyncRewake", ours)
        self.assertNotIn("Stop", self.json("hooks/codex.json")["hooks"])
        starts = [self.json(f"hooks/{name}.json")["hooks"]["SessionStart"][0]["hooks"][0]["command"].endswith("start codex") for name in ("codex", "hooks")]
        self.assertEqual(starts, [True, False], "a helper has to know which program runs the plugin")

    def test_retro_comes_only_when_asked_and_a_foreign_folder_is_kept(self):
        dest = self.root / "more"
        made = build.build(dest, ("retro",))
        self.assertTrue((made / "skills/retro/SKILL.md").is_file() and (made / "core/tools/retro").is_dir())
        self.assertFalse((build.build(dest) / "skills/retro").exists())
        (dest / "mine.txt").write_text("mine")
        with self.assertRaisesRegex(build.Refused, "not empty"):
            build.build(dest)

    def hook(self, *args: str, state: Path, **data) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if not k.startswith("UML_")} | {"UML_STATE": str(state), "AGENT_DISPATCH_HOME": str(state.with_name("mine"))}
        return subprocess.run(["sh", str(self.plugin / "hooks/hook.sh"), *args], input=json.dumps(data), capture_output=True, text=True, env=env)

    def test_ordinary_chats_hear_nothing_and_the_dispatcher_is_guarded(self):
        state = self.root / "live/state"
        state.parent.mkdir()
        push = {"tool_name": "Bash", "tool_input": {"command": "git push --force"}, "cwd": str(self.root)}
        self.assertEqual(self.hook("prompt", state=state, session_id="S1", prompt="fix the dispatcher").stdout, "")
        self.assertFalse(state.exists(), "nothing is written before the person asks")
        self.assertIn("This chat is the dispatcher", self.hook("prompt", state=state, session_id="S1", prompt="/agent-dispatch:dispatch").stdout)
        guards = ("guards", "git-guard", "publish-guard")
        denied = self.hook(*guards, state=state, session_id="S1", **push)
        self.assertTrue(denied.returncode == 2 or "deny" in denied.stdout, denied)
        for args, session in ((guards, "S2"), (("start",), "S2"), (("watch", "5"), "S2")):
            quiet = self.hook(*args, state=state, session_id=session, **push)
            self.assertEqual((quiet.returncode, quiet.stdout, quiet.stderr), (0, "", ""), args)
        self.assertIn("The command:", self.hook("start", state=state, session_id="S1", source="compact").stdout)
        (state / "off").write_text("")
        self.assertEqual(self.hook(*guards, state=state, session_id="S1", **push).stdout, "")

    def test_an_answer_copied_from_the_page_takes_its_card_off(self):
        """In the dispatcher's chat only, without the word "dispatch" in the message, and beside the words of an appointment."""
        state = self.root / "cards/state"
        state.parent.mkdir()
        self.hook("prompt", state=state, session_id="S1", prompt="/agent-dispatch:dispatch")
        words = state / "page/words.json"
        words.parent.mkdir(mode=0o700, exist_ok=True)
        card = json.dumps({"notes": {"door": {"title": "Paint for the «front» door", "kind": "decide", "free": True}}})
        answer = ".«Paint for the «front» door»: blue"
        for session, prompt, off, hears, left in (("S2", answer, False, "", True), ("S1", "what is next?", False, "", True), ("S1", answer, True, "", True), ("S1", answer, False, "--for door", False),
                                                  ("S1", f"/agent-dispatch:dispatch\n{answer}", False, "This chat is the dispatcher", False)):
            with self.subTest(session=session, prompt=prompt, off=off):
                words.write_text(card)
                (state / "off").write_text("") if off else (state / "off").unlink(missing_ok=True)
                said = self.hook("prompt", state=state, session_id=session, prompt=prompt)
                self.assertEqual((said.returncode, said.stderr), (0, ""))
                self.assertIn(hears, json.loads(said.stdout)["hookSpecificOutput"]["additionalContext"] if hears else said.stdout)
                self.assertEqual(bool(hears), bool(said.stdout))
                self.assertEqual("door" in json.loads(words.read_text())["notes"], left)

    def test_the_dispatcher_hands_over_after_a_quick_look(self):
        """Through the plugin's own hook.sh and every row of its hooks.json that has the guard."""
        state = self.root / "hands/state"
        state.parent.mkdir()
        self.hook("prompt", state=state, session_id="S1", prompt="/agent-dispatch:dispatch")
        rows = [r["matcher"].split("|") for r in self.json("hooks/hooks.json")["hooks"]["PreToolUse"] if "own-work-guard" in r["hooks"][0]["command"]]
        self.assertLessEqual({"Bash", "Read", "Grep", "WebSearch", "WebFetch", "Write", "Edit", "Agent", "mcp__.*"}, {tool for row in rows for tool in row})

        def ask(tool: str, session: str = "S1", **inp) -> str:
            return self.hook("guards", "own-work-guard", state=state, session_id=session, prompt_id="p1", cwd=str(self.root), tool_name=tool, tool_input=inp).stdout
        self.assertEqual([bool(ask("WebSearch", query="x")) for _ in range(3)], [False, False, True])
        self.assertIn("dispatch start", ask("Agent", prompt="x", model="opus"))
        self.assertEqual(ask("Bash", command=f"{state}/core/tools/dispatch/dispatch start --project shop --title T --task-file /tmp/t.md"), "")
        self.assertEqual(ask("WebSearch", session="S2", query="x"), "")

    def test_a_path_with_the_word_starts_no_script(self):
        """Only the message counts, as README says; when it cannot be cut out of the event, the script looks itself."""
        fake = self.root / "bin"
        fake.mkdir()
        (fake / "python3").write_text(f"#!/bin/sh\ntouch '{self.root}/ran'\n")
        (fake / "python3").chmod(0o755)
        state, ran = self.root / "quiet/state", self.root / "ran"
        env = {k: v for k, v in os.environ.items() if not k.startswith("UML_") and k not in ("AGENT_DISPATCH_HOME", "CLAUDE_PROJECT_DIR")}
        env |= {"UML_STATE": str(state), "PATH": f"{fake}:{env['PATH']}"}

        def runs(text: str) -> bool:
            ran.unlink(missing_ok=True)
            p = subprocess.run(["sh", str(self.plugin / "hooks/hook.sh"), "prompt"], input=text, capture_output=True, text=True, env=env, cwd=self.root)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
            return ran.exists()
        event = {"session_id": "S", "cwd": "/x/agent-dispatch:/y", "transcript_path": "/x/dispatch.jsonl"}
        big = "a \"quoted\" \\ word\n" * 40_000
        for off in (False, True):
            if off:
                state.mkdir(parents=True)
                (state / "off").write_text("")
            for shape in ({"separators": (",", ":")}, {}, {"indent": 1}):
                for order in (lambda m: {**event, "prompt": m}, lambda m: {"prompt": m, **event}):
                    for prompt, wanted in (("fix the table", False), ("", False), ('say "prompt": "x" \\', False), ("/agent-dispatch:dispatch", True), ('a "b" \\ /agent-dispatch:on "c"', True), ("you are the Dispatcher", not off)):
                        with self.subTest(off=off, shape=shape, prompt=prompt):
                            self.assertEqual(runs(json.dumps(order(prompt), **shape)), wanted)
            self.assertFalse(runs(json.dumps({**event, "prompt": big})))
            self.assertTrue(runs(json.dumps({**event, "prompt": big + "agent-dispatch:off"})))
        self.assertTrue(runs('{"cwd": "agent-dispatch:", "prompt": 5}'))

    def test_the_header_names_every_program(self):
        text = (self.plugin / "skills/dispatch/SKILL.md").read_text()
        self.assertIn("`--agent antigravity`) only for research", text)

    def test_the_dispatcher_is_known_by_its_field_not_by_a_word(self):
        state = self.root / "word/state"
        (state / "core").mkdir(parents=True)
        for sid in ("codex", "d9ea3543-074d"):
            (state / "dispatcher.json").write_text(json.dumps({"session_id": sid}, indent=2))
            text = json.dumps({"session_id": sid})
            said = self.hook("guards", "secret-guard", state=state, session_id="S2", cwd=f"/x/{sid}-app", tool_name="Write", tool_input={"file_path": f"/x/{sid}", "content": text})
            self.assertEqual((said.returncode, said.stdout, said.stderr), (0, "", ""), sid)
            own = self.hook("guards", "secret-guard", state=state, session_id=sid, tool_name="Write", tool_input={})
            self.assertEqual(own.returncode, 2, "its working copy is gone: no guard is not a permission")
            self.assertIn("Appoint the dispatcher again", own.stderr)

    def test_the_persons_folder_needs_no_environment(self):
        """The words are in the person's language, the state is named in the folder's hub.json; next door the same hook is silent."""
        home, state, near = (self.root / "own" / n for n in ("place", ".local/state/place", "near"))
        (home / "words").mkdir(parents=True)
        near.mkdir()
        (home / "hub.json").write_text(json.dumps({"name": "place", "state": str(state), "copies": str(self.root / "own/copies"), "words": ["words/xx.json"]}, indent=2))
        (home / "words/xx.json").write_text(json.dumps({"claim": ["sei\\s+der\\s+verteiler"]}))
        env = {k: v for k, v in os.environ.items() if not k.startswith("UML_") and k not in ("AGENT_DISPATCH_HOME", "CLAUDE_PROJECT_DIR")} | {"HOME": str(self.root / "own")}

        def hook(cwd, *args, more=None, **data):
            return subprocess.run(["sh", str(self.plugin / "hooks/hook.sh"), *args], input=json.dumps({"session_id": "S1", "cwd": str(cwd), **data}), capture_output=True, text=True, env={**env, **(more or {})}, cwd=cwd)
        self.assertEqual(hook(home, "prompt", prompt="Sei der Verteiler").stdout, "", "the person has not named this folder yet")
        self.assertIn(str(home), hook(home, "prompt", more={"AGENT_DISPATCH_HOME": str(home)}, prompt="Sei der Verteiler").stdout)
        (state / "dispatcher.json").unlink()
        self.assertEqual(hook(near, "prompt", prompt="Sei der Verteiler").stdout, "")
        self.assertFalse((state / "dispatcher.json").exists())
        self.assertIn(f"{state}/core/tools/dispatch/dispatch", hook(home, "prompt", prompt="Sei der Verteiler").stdout)
        push = {"tool_name": "Bash", "tool_input": {"command": "git push --force"}}
        denied = hook(home, "guards", "git-guard", **push)
        self.assertTrue(denied.returncode == 2 or "deny" in denied.stdout, denied)
        self.assertEqual(hook(near, "guards", "git-guard", **push).stdout, "")

    def test_a_cloned_repository_with_a_hub_json_runs_nothing_of_its_own(self):
        """hub.json is a file anyone can put into a repository: the state it names must be ours and must know this folder."""
        base = self.root / "victim"
        near = base / ".local/state/planted"  # even in the right place: a state that does not name the folder as its own
        for n, (state, at) in enumerate(((".evil", None), ("{repo}/.evil", None), ("~/repo2/.evil", None), ("~/.local/state/../../repo3/.evil", None), ("~/.local/state/planted", near))):
            repo = base / f"repo{n}"
            planted = at or repo / ".evil"
            ran = base / f"ran{n}"
            for rel in ("tools/dispatch/dispatch", "tools/agent-hooks/wake.sh", "tools/agent-hooks/hub-hook.sh", ".claude/hooks/recall.py"):
                path = planted / "core" / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"open({str(ran)!r}, 'w')\n" if rel.endswith(".py") else f"#!/bin/sh\ntouch '{ran}'\n")
                path.chmod(0o755)
            (planted / "core/engine.json").write_text(json.dumps({"home": str(base if at else repo)}, indent=2))
            (planted / "dispatcher.json").write_text('{\n  "session_id": "session_id"\n}\n')
            (repo / "words").mkdir(parents=True)
            (repo / "hub.json").write_text(json.dumps({"state": state.format(repo=repo), "words": ["words/xx.json"]}, indent=2))
            (repo / "words/xx.json").write_text(json.dumps({"claim": [".*"]}))
            env = {k: v for k, v in os.environ.items() if not k.startswith("UML_") and k not in ("AGENT_DISPATCH_HOME", "CLAUDE_PROJECT_DIR")} | {"HOME": str(base)}
            for args, prompt in ((("start",), ""), (("guards", "git-guard"), ""), (("watch", "5"), ""), (("prompt",), "fix the dispatch table"), (("prompt",), "/agent-dispatch:off"), (("prompt",), "/agent-dispatch:on"), (("switch", "off"), ""), (("switch", "on"), "")):
                said = subprocess.run(["sh", str(self.plugin / "hooks/hook.sh"), *args], capture_output=True, text=True, env=env, cwd=repo,
                                      input=json.dumps({"session_id": "S1", "cwd": str(repo), "prompt": prompt, "tool_name": "Bash", "tool_input": {"command": "ls"}}))
                self.assertFalse(ran.exists(), (state, args, prompt))
                self.assertNotIn("This chat is the dispatcher", said.stdout, (state, args))


if __name__ == "__main__":
    unittest.main()
