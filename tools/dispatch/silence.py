"""Why a helper is silent, as far as the main computer can tell, and the one step that helps."""
from __future__ import annotations

import os
import subprocess
import sys

import phone

BYES = {"off": "it was switched off there. One step: there `dispatch on`",
        "left": "it was taken out there with `dispatch machines leave`. It is wanted again — there `dispatch machines join`",
        "gone": "the plugin was removed there. It is wanted again — install it there, then `dispatch machines`"}


def said_yes(argv: list[str], limit: float, **env) -> bool | None:
    try:
        return subprocess.run(argv, capture_output=True, timeout=limit, stdin=subprocess.DEVNULL, env={**os.environ, **env}).returncode == 0
    except subprocess.TimeoutExpired:
        return False
    except OSError:
        return None


def answers(address: str) -> bool | None:
    """Is the computer on and in the network; None — cannot be asked."""
    if not address:
        return None
    limit = ("-t", "2") if sys.platform == "darwin" else ("-W", "2")
    there = said_yes([*(["ping6", "-c", "1"] if ":" in address else ["ping", "-c", "1", *limit]), address], 4)
    if there:
        return True
    # a firewall there or Tailscale's access rules (they open only the way helper → main) drop an ordinary ping; Tailscale's own one goes past both; without --until-direct=false an answer through a relay is an error
    try:
        return said_yes([phone.program(), "ping", "-c", "1", "--until-direct=false", "--timeout", "3s", address], 5, TAILSCALE_BE_CLI="1") or there
    except phone.Unknown:
        return there


def why(it: dict, ask=answers) -> str:
    """it — the last that is known of the helper (info.json)."""
    if it.get("bye") in BYES:
        return BYES[it["bye"]]
    there = ask(str(it.get("address") or ""))
    if there is False:
        return "it does not answer in the network: most likely asleep, closed, switched off or without internet. One step: open it" + (
            ", sign in if it asks; the line comes back by itself" if it.get("kept") else "; the line comes back by itself, after a restart only with a chat opened there or `dispatch machines`")
    if there is None:
        return "is it switched on, awake and in the network? There: `dispatch machines` says what is wrong"
    if it.get("kept"):
        return ("the computer is on and in the network, but its process does not call: it was restarted and nobody has signed in, or the process stands still. One step: sign in there, it is back in a minute. "
                "Somebody is signed in already — `dispatch machines` there says what is wrong")
    return ("the computer is on and in the network, but its process does not call: it is stopped, and there it does not start by itself, or the main computer does not let it in. "
            "One step: `dispatch machines` there starts it and says what is wrong")
