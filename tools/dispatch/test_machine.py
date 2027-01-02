"""machine.py: every row of the table and its borders, the person's own numbers, the one heavy place. Load, heat and disk are made up."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import heat  # noqa: E402
import heavy  # noqa: E402
import machine  # noqa: E402
import machine_rules  # noqa: E402
from machine import Answer, Now  # noqa: E402

T = 1_800_000_000.0
HALF_HOUR = 1800


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.rules = machine_rules.load(self.state)
        patch = mock.patch.object(heat, "MAC", True)
        patch.start()
        self.addCleanup(patch.stop)

    def go(self, kind, waited=0, load=0.0, disk=500, level=0, stage=None):
        return machine.decide(kind, Now(load, disk, level, level if stage is None else stage), self.rules, waited).go


class TestTable(Case):
    def test_every_stage_for_every_kind(self):
        table = {0: (True, True, True), 1: (True, False, True), 2: (False, False, False), 3: (False, False, False)}
        for level, expected in table.items():
            self.assertEqual(tuple(self.go(kind, level=level) for kind in ("agent", "heavy", "render")), expected, level)

    def test_hot_for_less_than_two_minutes_is_treated_as_warm(self):
        self.assertEqual([self.go(kind, level=2, stage=1) for kind in ("agent", "heavy", "render")], [True, False, True])

    def test_borders_of_load_and_disk(self):
        for kind in ("agent", "heavy"):
            self.assertEqual([self.go(kind, load=x) for x in (2.0, 2.01)], [True, False])
            self.assertEqual([self.go(kind, disk=x) for x in (15, 14.9)], [True, False])
        self.assertTrue(self.go("render", load=9, disk=1), "a render that runs is stopped only by heat")

    def test_after_half_an_hour_warmth_and_load_do_not_hold(self):
        for state in ({"level": 1}, {"load": 3}, {"level": 0, "stage": 1}):
            self.assertEqual([self.go("heavy", waited, **state) for waited in (HALF_HOUR - 1, HALF_HOUR)], [False, True], state)

    def test_a_hot_mac_and_a_full_disk_hold_after_it_too(self):
        for state in ({"level": 2}, {"level": 2, "stage": 1}, {"level": 1, "stage": 2}, {"level": 0, "stage": 2}, {"level": 3}, {"disk": 5}, {"level": 2, "load": 3}):
            self.assertFalse(self.go("heavy", 10 * HALF_HOUR, **state), state)
        self.assertFalse(self.go("agent", 10 * HALF_HOUR, level=2))
        self.assertFalse(self.go("render", 10 * HALF_HOUR, level=1, stage=2), "a hot Mac is over after a calm minute, not after half an hour")

    def test_no_answer_of_the_sensor_leaves_load_and_disk_and_says_so(self):
        answer = machine.decide("heavy", Now(0.5, 500, None), self.rules)
        self.assertTrue(answer.go)
        self.assertIn("does not say how hot", answer.line())
        self.assertFalse(self.go("heavy", load=3, level=None))
        with mock.patch.object(heat, "MAC", False):
            self.assertEqual(machine.decide("agent", Now(0.5, 500, None), self.rules).line(), "may start")

    def test_what_holds_it_is_named(self):
        self.assertEqual([w for w, _ in machine.decide("agent", Now(3, 5, 3, 3), self.rules).why], ["heat", "disk", "load"])
        self.assertIn("load 1.5", machine.decide("agent", Now(1.5, 500), self.rules).line())


class TestOwnRules(Case):
    def test_a_number_of_the_person_is_used_without_touching_code(self):
        self.assertEqual(machine_rules.change(self.state, ["load_per_core.agent=3", "heat.hot.agent=go", 'heavy_scripts=["tools/play.mjs"]']), [])
        self.rules = machine_rules.load(self.state)
        self.assertTrue(self.go("agent", load=2.5, level=2))
        self.assertFalse(self.go("heavy", load=2.5))
        self.assertEqual(self.rules["heavy_scripts"], ["tools/play.mjs"])
        machine_rules.change(self.state, ["load_per_core.agent="])
        self.assertEqual(machine_rules.load(self.state)["load_per_core"]["agent"], 2)

    def test_a_wrong_value_is_refused_and_a_broken_file_leaves_the_shipped_rules(self):
        for pair in ("wait_minutes=long", "heat.hot.agent=maybe", "nothing=1", "calm_seconds=-1", "heat=1", "wait_minutes.x=1", "wait_minutes"):
            self.assertTrue(machine_rules.change(self.state, [pair]), pair)
        self.assertFalse((self.state / "machine.json").exists())
        for text in ("{", "[]", '{"wait_minutes": "x"}'):
            (self.state / "machine.json").write_text(text)
            rules = machine_rules.load(self.state)
            self.assertEqual((rules["wait_minutes"], len(rules["wrong"])), (30, 1), text)
        self.assertIn("machine.json", machine.lines(self.state, T)[0])


class Clocked(Case):
    def setUp(self):
        super().setUp()
        self.now, self.said = T, []

    def ask(self, kind, levels, load=0.0):
        """levels: {second: level}, each holds until the next."""
        def answer(waited, now):
            level = levels[max(at for at in levels if at <= now - T)]
            heat.look(self.state, now, lambda: level, lambda state: [])
            return machine.decide(kind, Now(load, 500, level, heat.stage(self.state, level, now)), self.rules, waited)
        return answer

    def sleep(self, sec):
        self.seen = heavy.waiting(self.state)
        self.now += sec

    def take(self, levels, pid=None, **kw):
        return heavy.take(self.state, "the clip", "game-1", pid or os.getpid(), self.ask("heavy", levels, **kw), lambda: self.now, self.sleep, self.said.append)


class TestWait(Clocked):
    def test_a_free_place_is_taken_at_once_and_in_silence(self):
        self.assertEqual((self.take({0: 0}), self.now, self.said), (0, T, []))
        self.assertEqual(heavy.holder(self.state)["what"], "the clip")

    def test_a_warm_mac_is_waited_for_until_a_calm_minute(self):
        self.assertEqual((self.take({0: 1, 90: 0, 120: 1, 150: 0}), self.now - T), (0, 210))
        self.assertEqual([(w["what"], w["run"], w["why"], w["until"]) for w in self.seen], [("the clip", "game-1", "heat", T + HALF_HOUR)])
        self.assertEqual(heavy.waiting(self.state), [], "whoever waited is off the list")

    def test_the_limit_starts_on_a_warm_one_and_not_on_a_hot_one(self):
        self.assertEqual((self.take({0: 1}), self.now - T), (0, HALF_HOUR))
        heavy.release(self.state, os.getpid())
        self.now = T
        self.assertEqual((self.take({0: 1, 600: 2}), self.now - T), (machine.LATER, HALF_HOUR))
        self.assertIsNone(heavy.holder(self.state))
        self.assertIn("not started", self.said[-1])

    def test_a_render_is_paused_when_hot_and_goes_on_after_a_calm_minute(self):
        pause = lambda levels, check=False: heavy.pause(self.state, "the clip", "game-1", check, self.ask("render", levels), lambda: self.now, self.sleep, self.said.append)  # noqa: E731
        self.assertEqual((pause({0: 1}), self.now), (0, T))
        self.assertEqual(pause({0: 3}, check=True), machine.LATER)
        self.assertEqual((pause({0: 3, 100: 1, 200: 0}), self.now - T), (0, 270))
        self.assertEqual(self.seen[0]["why"], "pause")

    def test_a_hot_mac_holds_a_paused_render_past_the_limit(self):
        heavy.pause(self.state, "x", "", False, self.ask("render", {0: 3, 2 * HALF_HOUR: 0}), lambda: self.now, self.sleep, self.said.append)
        self.assertEqual(self.now - T, 2 * HALF_HOUR + 60, "and the calm minute")


class TestPlace(Clocked):
    def process(self, *argv):
        p = subprocess.Popen(argv or ["sleep", "60"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def test_two_do_not_run_at_once_and_a_dead_one_holds_nothing(self):
        other = self.process()
        self.assertTrue(heavy.claim(self.state, "another render", "", other.pid, T))
        self.assertFalse(heavy.claim(self.state, "mine", "", os.getpid(), T))
        real = self.sleep

        def sleep(sec):
            real(sec)
            if self.now - T == 60:  # killed, it could not clean up
                other.kill()
                other.wait()
        self.sleep = sleep
        self.assertEqual((self.take({0: 0}), self.now - T), (0, 60))
        self.assertEqual(self.seen[0]["why"], "turn")
        self.assertIn("another render", self.said[0])

    def test_blender_left_by_a_killed_script_still_holds_the_place(self):
        blender = Path(self.tmp_dir()) / "blender"
        blender.symlink_to("/bin/sleep")  # a copy of a system program is killed by macOS
        script = subprocess.Popen(["/bin/sh", "-c", f'"{blender}" 60 & echo $!; wait'], stdout=subprocess.PIPE, text=True, start_new_session=True)
        child = int(script.stdout.readline())
        self.addCleanup(script.stdout.close)
        heavy.claim(self.state, "render", "", script.pid, T)
        script.kill()
        script.wait()
        try:
            self.assertEqual(heavy.holder(self.state)["what"], "render")
        finally:
            os.kill(child, 9)
        for _ in range(50):
            if not heavy.holder(self.state):
                break
            time.sleep(0.1)
        self.assertIsNone(heavy.holder(self.state))

    def tmp_dir(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return tmp.name

    def test_whoever_asked_and_is_gone_does_not_stay_in_line(self):
        script = self.process()
        real = self.sleep

        def sleep(sec):
            real(sec)
            script.kill()
            script.wait()
        self.sleep = sleep
        self.assertEqual((self.take({0: 1}, pid=script.pid), self.now - T, heavy.holder(self.state)), (machine.LATER, heavy.TICK, None))

    def test_a_number_given_to_another_process_is_not_the_holder(self):
        heavy.claim(self.state, "x", "", self.process().pid, T)
        path = self.state / "heavy/holder.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "born": "Mon Jan 1 00:00:00 2024"}))
        self.assertIsNone(heavy.holder(self.state))
        for text in ("{", "[]", '{"pid": "1"}', '{"pid": -1}'):
            path.write_text(text)
            self.assertIsNone(heavy.holder(self.state), text)

    def test_a_script_inside_heavy_work_passes_even_when_warm(self):
        heavy.claim(self.state, "the whole", "", os.getpid(), T)
        self.assertEqual((self.take({0: 1}, pid=self.process().pid), self.now), (0, T))

    def test_the_wait_for_a_turn_has_an_end_and_does_not_eat_the_half_hour(self):
        other = self.process()
        heavy.claim(self.state, "stuck", "", other.pid, T)
        machine_rules.change(self.state, ["turn_minutes=20", "wait_minutes=10"])
        self.rules = machine_rules.load(self.state)
        self.assertEqual((self.take({0: 0}), self.now - T), (machine.LATER, 20 * 60))
        self.now = T
        real = self.sleep

        def sleep(sec):
            real(sec)
            if self.now - T == 900:
                heavy.release(self.state, other.pid)
        self.sleep = sleep
        self.assertEqual((self.take({0: 1}), self.now - T), (0, 900 + 600))

    def wait_of(self, since, short=False):
        pid = self.process().pid
        heat.write(self.state / f"heavy/waits/{pid}.json", {"what": "a film", "run": "x", "why": "turn", "since": since, "until": T + 9e5, "seen": T + 9e5, "born": heavy.born(pid), "short": short})
        return pid

    def test_short_work_passes_between_two_long_ones_but_not_twice_in_a_row(self):
        """A fix of a minute waited behind long jobs that had come earlier."""
        (self.state / "heavy/waits").mkdir(parents=True)
        film = self.wait_of(T - 600)
        take = lambda short: heavy.take(self.state, "one shot", "game-1", os.getpid(), self.ask("heavy", {0: 0}), lambda: self.now, self.sleep, self.said.append, short=short)
        self.assertEqual((take(True), self.now), (0, T), "past the film that waits")
        heavy.release(self.state, os.getpid())
        self.assertEqual(take(True), machine.LATER, "the film's turn: it does not wait for ever")
        (self.state / f"heavy/waits/{film}.json").unlink()
        self.assertEqual(take(False), 0)
        heavy.release(self.state, os.getpid())
        self.wait_of(self.now - 60)
        self.assertEqual(take(True), 0, "a long one has worked since")

    def test_a_long_one_lets_the_short_one_go_first(self):
        (self.state / "heavy/waits").mkdir(parents=True)
        shot = self.wait_of(T + 60, short=True)

        def sleep(sec):
            self.now += sec
            if self.now == T + 30:
                (self.state / f"heavy/waits/{shot}.json").unlink()
        self.sleep = sleep
        self.assertEqual((self.take({0: 0}), self.now - T), (0, 30))

    def test_who_came_first_goes_first_unless_it_is_silent(self):
        first = self.process()
        path = self.state / f"heavy/waits/{first.pid}.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"what": "earlier", "run": "", "why": "heat", "since": T - 5, "until": T + 9, "seen": T}))
        self.assertEqual(self.take({0: 0}), 0)
        self.assertGreaterEqual(self.now - T, heavy.SILENT)
        self.assertIn("earlier", self.said[0])

    def test_the_command_becomes_the_work_and_leaves_the_place(self):
        env = {**os.environ, "UML_STATE": str(self.state), "UML_RUN": "", "UML_ROLE": "", "UML_HEAT_LEVEL": "0", "UML_LOAD_PER_CORE": "0", "UML_DISK_FREE_GB": "500"}
        tool = [sys.executable, "-B", machine.__file__]
        inner = f"import json, os, sys; sys.exit(7 if json.load(open({str(self.state / 'heavy/holder.json')!r}))['pid'] == os.getpid() else 1)"
        self.assertEqual(subprocess.run([*tool, "run", "--for", "x", "--", sys.executable, "-c", inner], env=env).returncode, 7)
        self.assertIsNone(heavy.holder(self.state))
        self.assertEqual(subprocess.run([*tool, "run", "--", "/no/such"], env=env, capture_output=True).returncode, 127)
        self.assertEqual(subprocess.run([*tool, "run"], env=env, capture_output=True).returncode, 2)
        script = f'"{sys.executable}" -B "{machine.__file__}" take --for x && "{sys.executable}" -c "import json,os; assert json.load(open(\'{self.state}/heavy/holder.json\'))[\'pid\'] == os.getppid()"; echo $?'
        self.assertEqual(subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True).stdout.strip(), "0")
        for level, code in (("0", 0), ("1", 0), ("3", machine.LATER)):
            p = subprocess.run([*tool, "check", "agent"], env={**env, "UML_HEAT_LEVEL": level}, capture_output=True, text=True)
            self.assertEqual((p.returncode, p.stdout.count("\n")), (code, 1), p.stderr)
        refused = subprocess.run([*tool, "rules", "--set", "wait_minutes=1"], env={**env, "UML_ROLE": "lead"}, capture_output=True, text=True)
        self.assertEqual(refused.returncode, 2)


if __name__ == "__main__":
    unittest.main()
