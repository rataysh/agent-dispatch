# plugin — the plugin for Claude Code and Codex, built from this repository

`python3 tools/plugin/build.py` makes `.claude-plugin/marketplace.json` and `plugins/agent-dispatch/` in the root of this repository. They are committed: people install the plugin straight from the git server. Do not edit them by hand. A source file git does not have stops the build: `git add` it first. `build.py --check` and the test say when they are older than the sources. Nothing is sent anywhere.

`build.py <folder> [--with retro] [--with binary]` makes the same catalogue elsewhere, for example in `dist/` (git does not have it), if needed with `retro` and a built `agent-term` for this machine. If the plugin is installed from `dist/`, a checked version reaches it only after `build.py dist`, and then `claude plugin update`; the ordinary build says when `dist/` has another version.

- `core/` of the plugin is the files of this repository without tests, the demo project and the installer; the code is not forked. README is the one in the root; links to files the plugin does not have become plain words.
- `parts/` — what only the plugin has: `hooks/hook.sh` (silent in every chat but the dispatcher's), `hooks/idle.ts` (the dispatcher's chat is compacted before its cache expires already from 100 thousand tokens; needs Claude Code with hooks modules, Codex does not get it; tests in `idle.test.ts`), the skills `dispatch`, `on`, `off`, the rules of agents. A file `<path>.in` becomes `<path>`; with the ending its rules do not act here.
- `icon.svg` is the source of `icon.png`: chats that come together in one point. The catalogue takes the icon once, with the first submission. To draw it again: `chrome --headless --default-background-color=00000000 --window-size=1024,1024 --screenshot=icon.png icon.svg`.
- A new version is `version` in `parts/plugin.json.in`: without it nothing updates for those who have the plugin. Raise it for every build that somebody may install, `dist/` included, and write it in [CHANGELOG.md](../../CHANGELOG.md): a test looks for it there. `build.py <folder>` refuses to put another build under the number the folder already has; the plugin in this repository is not checked so, raise the number before publishing. The working copy of the tool also compares the build itself, not only the number.

Before publishing: `claude plugin validate plugins/agent-dispatch --profile directory --strict`, and an install from a clean clone with separate settings (`CLAUDE_CONFIG_DIR`, `CODEX_HOME`):

```bash
claude plugin marketplace add <clone>
claude plugin install agent-dispatch@agent-dispatch
```

Tests: `python3 -m unittest discover tools/plugin`.
