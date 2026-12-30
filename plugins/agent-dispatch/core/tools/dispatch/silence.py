"""Why a helper is silent, as far as the main computer can tell, and the one step that helps."""
from __future__ import annotations

import subprocess
import sys

BYES = {"off": "it was switched off there. One step: there `dispatch on`",
        "left": "it was taken out there with `dispatch machines leave`. It is wanted again — there `dispatch machines join`",
        "gone": "the plugin was removed there. It is wanted again — install it there, then `dispatch machines`"}


def answers(address: str) -> bool | None:
    """Is the computer on and in the network; None — cannot be asked."""
    if not address:
        return None
    limit = ("-t", "2") if sys.platform == "darwin" else ("-W", "2")
    argv = ["ping6", "-c", "1"] if ":" in address else ["ping", "-c", "1", *limit]
    try:
        return subprocess.run([*argv, address], capture_output=True, timeout=4, stdin=subprocess.DEVNULL).returncode == 0
    except subprocess.TimeoutExpired:
        return False
    except OSError:
        return None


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
        return ("the computer is on and in the network, but its process does not call: most likely it was restarted and nobody has signed in. One step: sign in there, it is back in a minute. "
                "Still silent — `dispatch machines` there says what is wrong")
    return ("the computer is on and in the network, but its process does not call: it is stopped, and there it does not start by itself, or the main computer does not let it in. "
            "One step: `dispatch machines` there starts it and says what is wrong")
