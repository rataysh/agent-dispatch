"""The program for tests: build it under a lock and take a copy. cargo removes the ready file for a moment every time,
and a neighbouring test process would not find it."""
import fcntl
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent


def build_into(folder: Path) -> Path:
    (HERE / "target").mkdir(exist_ok=True)
    with open(HERE / "target/tests.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        got = subprocess.run(["cargo", "build", "--release", "--locked", "--quiet"], cwd=HERE, capture_output=True, text=True)
        if got.returncode:
            raise AssertionError(got.stderr[-2000:])
        return Path(shutil.copy2(HERE / "target/release/agent-term", folder / "agent-term"))
