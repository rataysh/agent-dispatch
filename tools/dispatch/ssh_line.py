"""How the helper calls the main computer over ssh, and what a failure means in plain words (assist.py uses both).

Only the link's own key may ever be used. With another key the person has for the same computer ssh would end in an ordinary shell there: no connection, and a door
nobody meant to open. `IdentityAgent=none` is not enough: a key named in the person's ssh config is tried too, and a shared connection (ControlPath) asks for no key at
all. So the config is not read (`-F none`), and only the way to the computer is taken from it by `ssh -G`. The agent stays: it may hold the passphrase of the link's key,
and with `IdentitiesOnly` it offers no other one.
"""
from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

import dispatch_core as core
import workshop

OPTIONS = ("BatchMode=yes", "ConnectTimeout=8", "ServerAliveInterval=15", "ServerAliveCountMax=3", "StrictHostKeyChecking=yes", "IdentitiesOnly=yes",
           "PreferredAuthentications=publickey", "ControlMaster=no", "ControlPath=none", "ClearAllForwardings=yes", "ForwardAgent=no", "IgnoreUnknown=UseKeychain", "UseKeychain=yes")
WAY = ("hostname", "port", "hostkeyalias", "userknownhostsfile", "globalknownhostsfile", "addressfamily", "bindaddress", "bindinterface", "proxycommand")
WORD = f"{workshop.BASE}-link"  # which command runs there the main computer decides by the key; an ordinary shell does not know this word
OWN = 255  # ssh itself failed; any other code is of what ran there


def way(to: str, config: str | None = None) -> list[str]:
    """The person may have a short name, a port or a jump for this computer in their ssh config."""
    try:
        done = subprocess.run(["ssh", *(["-F", config] if config else []), "-G", to], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return []
    if done.returncode != 0:
        return []
    said = dict(line.split(" ", 1) for line in done.stdout.splitlines() if " " in line)
    out = [f"{key}={said[key]}" for key in WAY if said.get(key) and said[key] != "none"]
    if (jump := said.get("proxyjump", "none")) != "none":  # the jump has its own key, by the person's config
        *before, last = jump.split(",")
        user, host, port = re.fullmatch(r"(?:(.+)@)?(\[[^]]+\]|[^:]+)(?::(\d+))?", last).groups()  # ssh -G prints it so, however it was written
        out.append("proxycommand=" + shlex.join(["ssh", *(["-F", config] if config else []), *(["-J", ",".join(before)] if before else []), *(["-l", user] if user else []), *(["-p", port] if port else []), "-W", "[%h]:%p", host.strip("[]")]))
    return out


def command(key: str, to: str, config: str | None = None) -> list[str]:
    options = [x for o in (*OPTIONS, *way(to, config)) for x in ("-o", o)]
    return ["ssh", "-F", "none", "-T", *options, "-i", str(Path(key).expanduser()), to, WORD]


def plain(said: str, code: int | None) -> str:
    """Why there is no connection. said — what came instead of an answer; code — how ssh ended, None — it has not."""
    said = core.clip(re.sub(r"(?m)^\*\* .*$", "", said), 300)  # ** — a warning of ssh about old algorithms
    if code == OWN:
        if "Permission denied" in said:
            return ("the main computer does not let the link's key in: its line is not in ~/.ssh/authorized_keys there, or the key has a passphrase that this computer does not remember. "
                    f"`dispatch machines add` on the main one prints the line ({said})")
        if "Host key verification failed" in said:
            return f"the main computer is not known here, or it is another one now: step 5 of \"Setting up the helper\" in MACHINES.md ({said})"
        return said or "ssh ended without a word"
    if "Traceback" in said:
        return f"the connection's program failed on the main computer: {said[-200:]}"
    if not said and code in (None, 0):
        return "the connection is closed"
    return (f"the main computer answered, but it was not the dispatcher: an ordinary shell or another program ({said or f'code {code}'}). Its line for this key in ~/.ssh/authorized_keys is not the one "
            "that `dispatch machines add` prints, or the tool is not at that path any more")
