# plugin — the plugin for Claude Code and Codex, built from this repository

`python3 tools/plugin/build.py [<folder>] [--with retro] [--with binary]` makes a catalogue of plugins in `dist/` (git does not have it). Nothing is sent anywhere.

- `build.py` — `core/` of the plugin is the files of this repository without tests, the demo project and the installer; the code is not forked. `retro` and a built `agent-term` (for this machine only) are added on request.
- `parts/` — what only the plugin has: `hooks/hook.sh` (silent in every chat but the dispatcher's), the skills `dispatch`, `on`, `off`, the rules of agents, README. A file `<path>.in` becomes `<path>`; with the ending its rules do not act here.
- A new version is `version` in `parts/plugin.json.in`: without it nothing updates for those who have the plugin. Check: `claude plugin validate --strict dist/plugins/agent-dispatch`.

Install from the folder, for one project only (run it there):

```bash
claude plugin marketplace add --scope project <this repository>/dist
claude plugin install --scope project agent-dispatch@agent-dispatch
```

Tests: `python3 -m unittest discover tools/plugin`.
