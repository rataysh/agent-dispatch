# lab-doctor

`tools/lab-doctor/lab-doctor.sh` — read only, about 2 minutes (it runs the guard tests): what this machine can do for the workshop (Claude Code, Orca or your own terminal host — what is chosen in `hub.json`, gh, python), whether offline checks of Claude hook behaviour pass, whether the process skills are in place in `.claude/skills/`, how much disk space there is. What a technology needs is added by its `stacks/<stack>/doctor.sh`: lines of the same form through `say <name> <ok|missing|error|unknown|info> "<detail>"`, the root is `$ROOT`. Run it on a new machine and after any environment setup. `missing` for what the current task does not need is fine.

`hook-contracts` and `hook-guards` are two offline sets of hook tests (`tools/agent-hooks/test_hooks.py` and `.claude/hooks/test_*.py`); they don't check event delivery in the app, see [agent-hooks](../agent-hooks/README.md).

Tests (a copy of the script in a temporary root, a fake `gh` from `testdata/fake-bin` in PATH): `python3 -m unittest discover -s tools/lab-doctor`.
