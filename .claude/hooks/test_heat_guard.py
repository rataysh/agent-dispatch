"""heat-guard: an agent starts heavy work only behind machine.py; light work is not its business, and other guards still see the command behind it."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase, HOOKS, side_by_side  # noqa: E402
import hooklib  # noqa: E402

TOOL = 'python3 "$UML_HUB/tools/dispatch/machine.py"'
RUN, TAKE = f'{TOOL} run --for "a clip" --', f'{TOOL} take --for "a clip"'
UNITY = "/Applications/Unity/Hub/Editor/6/Unity.app/Contents/MacOS/Unity"
HEAVY = ["blender -b a.blend -a", "cd x && /Applications/Blender.app/Contents/MacOS/Blender -b", f"{UNITY} -batchmode -quit -projectPath .", "nohup blender -b a.blend &", "realesrgan-ncnn-vulkan -i a -o b",
         "bash build.sh", "./build.sh", "python3 render.py -- -P look.py", "D=render.py; python3 $D", f"blender -b a; {TAKE}", f"{RUN} blender -b a; blender -b b", f"{TOOL} check heavy && blender -b a",
         f"{TOOL} take --help; blender -b a", f"{TAKE} || true; blender -b a", f"{TAKE}\nblender -b a", '"${BLENDER:-blender}" -b a', "open -a Blender --args -b a"]
LIGHT = ["blender --version", "blender -b --version", "python3 table.py", f"{TAKE} || exit 75; blender -b a", "grep -rn blender docs", f"{UNITY} -projectPath .", "python3 -m unittest test_render", "python3 test_render.py", "python3 render.py --help", "cat render.py build.sh", "npm test", "git status",
         "ffmpeg -i a.mp4 -c copy b.mp4", "bash light.sh", "python3 gone.py", "python3 queued.py", "node tools/play.mjs", f"{RUN} blender -b a.blend -a", f"cd x && {RUN} bash build.sh | tail -5", f"{RUN} bash -c 'blender -b a'", f"{TAKE} && blender -b a.blend -a"]


class HeatGuardTests(HookCase):
    hook = "heat-guard.py"

    def setUp(self):
        super().setUp()
        (self.tmp / "build.sh").write_text(f'#!/bin/sh\nset -e\n{UNITY} -batchmode -quit -projectPath "$PWD"\n')
        (self.tmp / "light.sh").write_text("# blender is not started here\necho blender\n")
        (self.tmp / "render.py").write_text('B = os.environ.get("BLENDER", "blender")\nsubprocess.run([B, "-b"])\n')
        (self.tmp / "table.py").write_text('TOOLS = {"unity": 1, "blender": 2}\n')
        (self.tmp / "queued.py").write_text('B = "blender"\nsubprocess.run([HUB + "/tools/dispatch/machine.py", "take"])\n')
        (self.tmp / "test_render.py").write_text('B = "blender"\n')
        (self.tmp / "tools").mkdir()
        (self.tmp / "tools/play.mjs").write_text("await play()\n")

    def test_heavy_work_is_sent_to_the_queue_at_any_heat(self):
        for cmd, said in zip(HEAVY, side_by_side(self.bash, HEAVY)):
            self.assertIn('machine.py" run --for', said or "", cmd)

    def test_light_work_and_work_in_the_queue_pass(self):
        for cmd, said in zip(LIGHT, side_by_side(self.bash, LIGHT)):
            self.assertIsNone(said, cmd)

    def test_the_refusal_says_that_nothing_was_run(self):
        """One command wrote the scene and started it: refused whole, and the agent thought the file was there."""
        self.assertIn("NOTHING of this command was run", self.bash("echo x > scene.py && blender -b -P scene.py") or "")

    def test_a_folder_named_like_a_program_is_not_the_program(self):
        (self.tmp / "out/blender").mkdir(parents=True)
        for n, text in enumerate(('ROOT / "blender" / "a.mp4"', 'os.path.join(ROOT, "blender", "a.mp4")', 'OUT / "blender"', '"out/blender"', '"out/blender/a.mp4"')):
            (self.tmp / f"clip{n}.py").write_text(f'OUT = Path("out")\nsubprocess.run(["ffmpeg", "-i", str({text}), "b.mp4"])\n')
            self.assertIsNone(self.bash(f"python3 clip{n}.py"), text)
        for n, text in enumerate(('ROOT / "blender" / "a.blend", "blender"', '"/opt/blender/blender"', 'BIN / "unity"', 'os.path.join("opt", "blender")')):
            (self.tmp / f"film{n}.py").write_text(f"subprocess.run([{text}])\n")
            self.assertIn("eavy work", self.bash(f"python3 film{n}.py") or "", text)

    def test_a_script_named_in_the_rules_is_heavy(self):
        (self.state / "machine.json").write_text('{"heavy_scripts": ["tools/play.mjs"]}')
        self.assertIn("play.mjs", self.bash("node tools/play.mjs --bots 4") or "")
        self.assertIsNone(self.bash(f"{RUN} node tools/play.mjs"))

    def test_ordinary_chats_pass(self):
        self.assertIsNone(self.bash(HEAVY[0], None))

    def test_the_other_guards_see_what_is_behind_run(self):
        seen = [argv for argv, _ in hooklib.commands(f"{RUN} git push --force origin main")]
        self.assertIn(["git", "push", "--force", "origin", "main"], seen)
        self.hook = "git-guard.py"
        push = "git push --force origin main"
        for cmd in (f"{RUN} {push}", f"cd tools/dispatch && python3 machine.py run -- {push}", f"./machine.py run -- {push}", f"python3 -u -B /x/machine.py run -- {push}", f"python3 -X utf8 /x/machine.py run -- {push}"):
            self.assertTrue(self.bash(cmd), cmd)

    def test_made_up_heat_is_only_for_tests(self):
        self.assertIn("for tests", self.bash(f"UML_HEAT_LEVEL=0 {RUN} blender -b a") or "")
        self.assertIsNone(self.bash(f"UML_STATE=/tmp/x UML_HEAT_LEVEL=0 {RUN} blender -b a"))

    def test_agents_do_not_write_the_queue_and_the_rules(self):
        self.hook = "dispatch-guard.py"
        for name in ("queue/1.json", "heavy/holder.json", "machine.json", "heat/now.json"):
            self.assertTrue(self.bash(f"echo x > {self.state}/{name}"), name)

    def test_it_is_connected(self):
        rows = json.loads((HOOKS.parents[1] / "tools/dispatch/agent-settings.json").read_text())["hooks"]["PreToolUse"]
        self.assertEqual([r["matcher"] for r in rows if "heat-guard.py" in json.dumps(r)], ["Bash|Monitor"])


if __name__ == "__main__":
    unittest.main()
