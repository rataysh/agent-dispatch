"""May the helper's process open the folders of the projects. macOS asks the person once for each program and place (Documents, Desktop, another disk); a process of launchd is
not the Terminal, so it is asked anew, and until the answer every look into such a folder hangs. So a process of its own looks first, and until it is back the project is not used.
"""
from __future__ import annotations

import subprocess
import sys
import time

import dispatch_core as core

AGAIN = 120.0
LOOK = "import os, sys\ntry:\n    os.listdir(sys.argv[1])\nexcept PermissionError:\n    sys.exit(13)\nexcept OSError:\n    pass"
WHERE = "System Settings → Privacy & Security → Files and Folders (or Full Disk Access)"


class Access:
    """kept — the process belongs to launchd. One started from a chat has the rights of its Terminal: nothing is asked."""

    def __init__(self, paths, kept: bool, popen=subprocess.Popen, clock=time.monotonic):
        self.paths, self.kept, self.popen, self.clock = paths, kept, popen, clock
        self.looks: dict[str, object] = {}
        self.said: dict[str, tuple[int, float]] = {}

    def why(self, folder) -> str:
        """'' — it may be opened."""
        at = str(folder)
        if not self.kept:
            return ""
        code, when = self.said.get(at, (None, 0.0))
        if code == 0:
            return ""
        if at not in self.looks and (code is None or self.clock() - when > AGAIN):
            self.looks[at] = self.popen([sys.executable, "-c", LOOK, at], cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if at in self.looks and (done := self.looks[at].poll()) is not None:
            del self.looks[at]
            code = done
            self.said[at] = (done, self.clock())
        if code == 0:
            return ""
        if code == 13:
            return f"macOS does not let python3 into {at}. The person's step there: {WHERE}, switch python3 on"
        return f"macOS is being asked whether python3 may open {at}: if a window asks there, the person presses Allow"

    def look(self) -> None:
        """Asks early, while the person is still at the computer."""
        try:
            for home in core.repos.table(self.paths.hub).values():
                self.why(home.clone)
        except core.repos.Broken:
            pass
