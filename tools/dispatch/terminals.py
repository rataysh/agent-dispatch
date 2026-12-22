"""Where agents' terminals live: in Orca (usually) or at our own host tools/agent-term (a trial, off).

New runs — by the key `terminals` in hub.json: `orca` | `own`; the variable UML_TERMINALS is stronger and is enough for one
`dispatch start`. A running one is found by itself: own handles start with `own_`. Commands and JSON are the same for both.

    python3 tools/dispatch/terminals.py build   # build agent-term; the first start in own mode does the same
    python3 tools/dispatch/terminals.py check   # is it built; code 1 — no, and what to install
    python3 tools/dispatch/terminals.py kind    # orca or own
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import workshop

PREFIX = "own_"
TOOL = "tools/agent-term"
BUILT = f"{TOOL}/target/release/agent-term"
STAMP = "target/release/agent-term.source"  # the sources it was built from
BUILD_SEC = 600
MAC = {"rust": "`brew install rust` (or rustup from https://rustup.rs)", "newer": "`brew upgrade rust` or `rustup update`",
       "compiler": "no Apple build tools. Install them: `xcode-select --install`"}
# The Rust of a Linux distribution is often older than needed: Ubuntu 24.04 has 1.75.
LINUX = {"rust": "rustup from https://rustup.rs (the package of a distribution may be older than 1.78)", "newer": "`rustup update` (rustup is at https://rustup.rs)",
         "compiler": "no C compiler, Rust links with it. Install it: `sudo apt install build-essential` (Debian, Ubuntu) or `sudo dnf install gcc` (Fedora)"}
INSTALL = MAC if sys.platform == "darwin" else LINUX
EVENTS = ("UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "PermissionRequest", "Elicitation",
          "ElicitationResult", "Stop", "StopFailure", "Interrupt", "SessionEnd")
HOOK = '[ -z "$AGENT_TERM_BIN" ] || "$AGENT_TERM_BIN" hook'


def kind(hub: Path | None = None) -> str:
    got = os.environ.get("UML_TERMINALS") or workshop.config(hub).get("terminals", "orca")
    if got not in workshop.TERMINALS:
        raise workshop.Broken(f"UML_TERMINALS={got}: only {', '.join(workshop.TERMINALS)}")
    return got


def is_own(handle: str | None) -> bool:
    return str(handle or "").startswith(PREFIX)


def folder(state: Path | None = None) -> Path:
    return Path(state or workshop.state_dir()) / "terms"


def any_own(where: Path) -> bool:
    return any(where.glob(f"{PREFIX}*.json"))


def binary(hub: Path | None = None) -> str | None:
    """The built program: named explicitly, in this copy, in the main copy."""
    hub = Path(hub or workshop.HUB)
    named = os.environ.get("AGENT_TERM_BIN")
    built = [Path(named)] if named else [hub / BUILT, workshop.main_copy(hub) / BUILT]
    return next((str(p) for p in built if os.access(p, os.X_OK)), None)


def missing() -> str:
    return "our own terminal host is not built: `python3 tools/dispatch/terminals.py build` in the main copy"


class NotBuilt(Exception):
    """The build failed; the text says what to install."""


def source(tool: Path) -> str:
    """A fingerprint of the sources: a file's date means nothing after git."""
    files = [tool / "Cargo.toml", tool / "Cargo.lock", *sorted((tool / "src").rglob("*.rs"))]
    return hashlib.sha256(b"\0".join(p.relative_to(tool).as_posix().encode() + b"\0" + p.read_bytes() for p in files)).hexdigest()


def cargo() -> str | None:
    """The build program; a chat's hook may have a shorter PATH than a terminal window."""
    usual = (Path.home() / ".cargo/bin/cargo", Path("/opt/homebrew/bin/cargo"), Path("/usr/local/bin/cargo"))
    return shutil.which("cargo") or next((str(p) for p in usual if os.access(p, os.X_OK)), None)


def no_rust() -> str:
    return f"no Rust, and it is needed once — to build our own terminal host. Install it: {INSTALL['rust']} and repeat"


def why_not(err: str) -> str:
    """The reason of a failed build in words: what the machine lacks."""
    low = err.lower()
    if any(x in low for x in ("linker `cc` not found", "xcrun: error", "no developer tools")):
        return f"{INSTALL['compiler']} and repeat"
    if "rustc" in low and ("is not supported" in low or "requires rustc" in low or "newer" in low):
        return f"Rust is older than 1.78. Update it: {INSTALL['newer']} and repeat"
    if any(x in low for x in ("could not resolve host", "failed to download", "download of", "spurious network error", "index.crates.io")):
        return "the libraries did not download from crates.io. The network is needed (once), then repeat"
    return "building agent-term failed: " + (" ".join(err.split())[-500:] or "no explanation")


def build(tool: Path) -> str:
    program = cargo()
    if not program:
        raise NotBuilt(no_rust())
    made_of = source(tool)
    env = {**os.environ, "PATH": os.pathsep.join([str(Path(program).parent), os.environ.get("PATH", "/usr/bin:/bin")])}
    env.pop("CARGO_TARGET_DIR", None)  # the program is looked for only in target of this folder
    try:
        p = subprocess.run([program, "build", "--release", "--locked", "--quiet"], cwd=tool, env=env, capture_output=True, text=True, timeout=BUILD_SEC)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise NotBuilt(why_not(str(e))) from e
    built = tool / "target/release/agent-term"
    if p.returncode or not os.access(built, os.X_OK):
        raise NotBuilt(why_not(p.stderr))
    (tool / STAMP).write_text(made_of)
    return str(built)


def ready(hub: Path | None = None, where: Path | None = None) -> str:
    """The program for a new run: none — build it, newer sources — rebuild it. While own terminals live, it is not changed under them."""
    hub = Path(hub or workshop.HUB)
    have = binary(hub)
    if os.environ.get("AGENT_TERM_BIN"):  # named explicitly: building is not our business
        if have:
            return have
        raise NotBuilt(missing())
    tool = next((r / TOOL for r in (workshop.main_copy(hub), hub) if (r / TOOL / "Cargo.toml").is_file()), None)
    if tool is None:
        if have:
            return have
        raise NotBuilt(f"the workshop has no folder {TOOL}")
    if have and (Path(have) != tool / "target/release/agent-term" or any_own(where or folder())):
        return have
    stamp = tool / STAMP
    if have and stamp.is_file() and stamp.read_text() == source(tool):
        return have
    print("building agent-term, this is once and takes up to a minute…", file=sys.stderr)
    try:
        return build(tool)
    except NotBuilt as e:
        if not have:
            raise
        print(f"agent-term stays as it was: {e}", file=sys.stderr)
        return have


def for_claude(settings: dict) -> None:
    """The state of a Claude agent comes from its own hooks (outside agent-term the command is silent); a plain view, not full-screen:
    that one keeps the past to itself, and neither `terminal read` nor scrolling the window sees it."""
    settings["tui"] = "default"
    hooks = settings.setdefault("hooks", {})
    for event in EVENTS:
        hooks.setdefault(event, []).append({"hooks": [{"type": "command", "command": HOOK, "timeout": 5}]})


def main(argv: list[str]) -> int:
    if argv not in (["build"], ["check"], ["kind"]):
        print("terminals: only build, check, kind", file=sys.stderr)
        return 2
    try:
        if argv == ["kind"]:
            print(kind())
        elif argv == ["build"]:
            print(f"done: {ready()}")
        else:
            have = binary()
            print(have or (missing() if cargo() else no_rust()))
            return 0 if have else 1
    except (NotBuilt, workshop.Broken) as e:
        print(f"terminals: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
