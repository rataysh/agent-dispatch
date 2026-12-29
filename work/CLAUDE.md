# work — the dispatcher's brief templates and the agents' problem journal

- `_template/` — `PROJECT.md` (project card), `lead.md`, `worker.md`, `research.md` (briefs; `dispatch start` fills the marks, the set is in [its README](../tools/dispatch/README.md)).
- `problems/` — agents' problems, a file `<YYYY-MM-DD>-<role>-<short>.md` with the fields "Protection" and `protection_state: done <test or file> | open | impossible <why>` ([CONTRACT](../tools/dispatch/CONTRACT.md)); once the protection is in place (code or a rule), delete the file.
- The state of running tasks is not here but in the state folder (`python3 tools/dispatch/workshop.py state`; `dispatch status` shows it).
