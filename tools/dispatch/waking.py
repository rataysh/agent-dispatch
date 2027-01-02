"""Has this Mac just woken, and is its processor busy right now? For machine.py.

The load average remembers the minute before. Right after waking everything wants to run at once, and for some minutes the average says "busy" though
nothing works any more. Then the processor itself is asked. Read inside this process, no other program.
"""
from __future__ import annotations

import ctypes
import struct
import sys
import time

FRESH = 300.0  # seconds after waking while the average is not believed
LOOK = 0.5  # seconds between two looks at the processor
IDLE = 0.5  # the share of the processor in work below which it is not busy
CPU_LOAD, STATES, IDLE_STATE = 3, 4, 2  # HOST_CPU_LOAD_INFO, CPU_STATE_MAX, CPU_STATE_IDLE


def woke() -> float | None:
    """When this Mac woke last; None — it has not slept, or it is not a Mac."""
    if sys.platform != "darwin":
        return None
    try:
        out, size = ctypes.create_string_buffer(16), ctypes.c_size_t(16)
        if ctypes.CDLL(None).sysctlbyname(b"kern.waketime", out, ctypes.byref(size), None, ctypes.c_size_t(0)):
            return None
        return float(struct.unpack_from("q", out)[0]) or None
    except (OSError, AttributeError, struct.error):
        return None


def ticks(lib, host) -> list[int] | None:
    out, count = (ctypes.c_uint32 * STATES)(), ctypes.c_uint32(STATES)
    return None if lib.host_statistics(ctypes.c_uint32(host), CPU_LOAD, out, ctypes.byref(count)) else list(out)


def busy(sleep=time.sleep) -> float | None:
    """The share of the whole processor in work during half a second, 0…1; None — no answer."""
    if sys.platform != "darwin":
        return None
    try:
        lib = ctypes.CDLL(None)
        host = lib.mach_host_self()
        before = ticks(lib, host)
        sleep(LOOK)
        after = ticks(lib, host)
    except (OSError, AttributeError):
        return None
    if not before or not after:
        return None
    spent = [(b - a) % 2**32 for a, b in zip(before, after)]  # the counters are 32 bits and turn over
    return 1 - spent[IDLE_STATE] / sum(spent) if sum(spent) else None


def load(average: float, limit: float) -> float:
    """The load per core to go by: the average, or what the processor says when the average is only an echo of waking."""
    if average <= limit or not (at := woke()) or not 0 <= time.time() - at < FRESH:
        return average
    now = busy()
    return average if now is None or now >= IDLE else min(average, now)
