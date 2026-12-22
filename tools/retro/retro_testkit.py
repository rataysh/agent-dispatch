"""Test fixtures: an invented chat and a temporary folder of chats. No pieces of real chats here."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import chats as ch      # noqa: E402
import retro            # noqa: E402

MAIN = ch.folder_name(ch.workshop.main_copy())
COPIES = ch.folder_name(ch.workshop.copies_dir())
LEAD = COPIES + "-{}-projects-demo-b"
LEAD_WORDS = "Your brief is in the file"   # how the dispatcher starts a lead (dispatch/agents.py)
T0 = datetime(2026, 12, 15, 12, tzinfo=timezone.utc).timestamp()


def iso(sec):
    return datetime.fromtimestamp(T0 + sec, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class Log:
    """Writes an invented chat line by line; time is seconds from T0."""

    made = 0

    def __init__(self):
        Log.made += 1
        self.rows, self.n, self.id = [], 0, Log.made

    def row(self, sec, **kw):
        self.n += 1
        self.rows.append({"timestamp": iso(sec), "uuid": f"{self.id}-{self.n}", **kw})
        return self

    def owner(self, sec, text, **kw):
        return self.row(sec, type="user", origin={"kind": "human"}, message={"content": text}, **kw)

    def user(self, sec, text, **kw):
        return self.row(sec, type="user", message={"content": text}, **kw)

    def call(self, sec, tid, cmd, name="Bash", mid=None, usage=None):
        inp = {"command": cmd} if name == "Bash" else {"file_path": cmd}
        return self.row(sec, type="assistant", message={
            "id": mid or "m" + tid, "usage": usage or {},
            "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]})

    def result(self, sec, tid, text="ok", error=False, **kw):
        return self.row(sec, type="user", toolUseResult=kw or {}, message={
            "content": [{"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": error}]})

    def run(self, sec, took, tid, cmd, text="ok", error=False, name="Bash"):
        return self.call(sec, tid, cmd, name).result(sec + took, tid, text, error)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name

    def save(self, log, folder=MAIN, name="aaaaaaaa-1", sub=None):
        parts = [self.base, folder] + ([name, "subagents", f"agent-{sub}.jsonl"] if sub else [name + ".jsonl"])
        path = os.path.join(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in log.rows)
        return path

    def load(self, since=-3600, until=86400):
        return ch.load(self.base, T0 + since, T0 + until)

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = retro.main(["--base", self.base, *argv])
        return code, out.getvalue(), err.getvalue()
