# agent-term — terminals for agents, without a window

A small program that keeps terminals with AI agents (Claude Code, Codex, Antigravity) alive in the background. You or a script start an agent, read its screen, type into it, and learn whether it is working, waiting for an answer or done. You can enter any terminal from your own window and leave again.

One process per terminal, no common server, no network port. macOS and Linux. It needs nothing else from this repository: copy the folder and build it.

## Build

Rust 1.78+ and a C compiler (macOS: `xcode-select --install`; Ubuntu, Debian: `sudo apt install build-essential`, and Rust from [rustup](https://rustup.rs): the package in Ubuntu 24.04 is too old).

```bash
cd tools/agent-term
cargo build --release --locked
target/release/agent-term --help
```

It is one file, `target/release/agent-term`; put it anywhere in your `PATH`.

## Try it

```bash
agent-term terminal create --worktree path:"$PWD" --title first --command claude
agent-term list                                     # own_…  unknown  first
agent-term attach own_…                             # watch and type; Ctrl-] leaves, the agent goes on
agent-term terminal send --terminal own_… --text "hello" --enter
agent-term terminal read --terminal own_… --limit 200
agent-term terminal close --terminal own_…
```

| Command | What it does |
| --- | --- |
| `list` | who is running and what they are doing |
| `attach <handle>` | your window: the screen, the past in the window's scrollback, typing; Ctrl-] detaches |
| `terminal create \| list \| send \| read \| close`, `agent list` | for scripts: the answer is JSON, `{"ok": true, "result": …}`; with `--json` an error is JSON too |
| `hook` | takes a Claude Code hook event from stdin; silent outside its own terminal |

The terminals are kept in `~/.local/state/agent-term`; another folder — `AGENT_TERM_DIR`.

## State of an agent

`working`, `waiting`, `done`; no events — `unknown`: it is not guessed from the screen.

- **Claude Code** — from its hooks. Add this command to the events `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `PostToolUseFailure`, `PermissionRequest`, `Elicitation`, `ElicitationResult`, `Stop`, `StopFailure`, `Interrupt`, `SessionEnd` in the settings of Claude Code (`dispatch` does it by itself):

  ```json
  {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "[ -z \"$AGENT_TERM_BIN\" ] || \"$AGENT_TERM_BIN\" hook", "timeout": 5}]}]}}
  ```

- **Codex and Antigravity** — from their own messages to the terminal, [OSC 7501](https://superlogical.com/rex/docs/build/program-status); nothing to set up. Antigravity first asks whether the terminal understands such messages, and agent-term answers.
- Codex does not report a question it asked without stopping the turn ("? 1 question"): it stays `working`. A permission window it does report.

## How it works

- **A holder crashed** — one terminal is lost; the next `list` stops its agent and writes to `agent-term.log`.
- **Access** — the folder 0700, the socket 0600, and the holder checks that the caller is the same user.
- **History** — up to 2000 lines per terminal, old ones are pushed out. `terminal read --limit N` gives it together with the screen, `--screen` — only the screen. A full-screen program keeps the past to itself, so start Claude with `"tui": "default"` in its settings and Codex with `--no-alt-screen`. When the width of the window changes, Claude may print a few lines a second time.
- **Closing** — a polite signal to the whole process tree, after 5 s a hard one. It does not find what the agent itself detached from itself earlier.
- **Environment** — clean: variables of another Claude session do not carry over; `PATH` is assembled by your login shell.
- **Memory** — ≈ 3 MB per terminal, ≈ 13 MB with full history (measured on macOS), without the agents themselves.

What is missing: a window with tabs, a phone, recovery after a reboot, Windows.

**Another system.** Everything that depends on the system is in `src/sys`: `unix.rs` is common, `macos.rs` and `linux.rs` are what differs (who is calling, the table of processes). Another system is one more file with the same functions.

## In agent-dispatch

The dispatcher uses it when `hub.json` has `"terminals": "own"`, as in the published `agent-dispatch`; with `orca` or without the key — the Orca app, whose six commands and JSON are repeated here. One launch: `UML_TERMINALS=own tools/dispatch/dispatch start …`. A window to an agent: `dispatch attach <run>`.

It is built by itself at the first launch; ahead of time — `python3 tools/dispatch/terminals.py build`. After the sources change it is rebuilt at the next launch when no terminals are left: the program does not change under live ones. The dispatcher keeps the terminals in `<workshop state>/terms`.

## What was verified

- **macOS, live agents:** Claude Code — a turn, a question on screen, an answer, Escape, a person attaching, an emergency stop of the holder; Codex 0.178 — launch, brief, permission window, answer, interrupted turn, exit; Antigravity 1.6.1 — launch, brief, question on screen, answer, end of turn. History in all three — 90–100 lines in a row without losses.
- **Linux (Ubuntu 24.04, x86-64 and ARM):** the build and all tests, in December 2026; later changes are checked there only by hand (`.github/workflows/check.yml`). The programs in the terminals are stubs.
- **Not verified:** live agents on Linux, other distributions, work for many days in a row. On Linux the system may be set to stop your programs when you log out (`KillUserProcesses` of systemd).

## Checks

`python3 -m unittest discover tools/agent-term` (from the folder itself: `python3 -m unittest`) builds the program, runs the Rust rules and the whole path with stubs. The link with the dispatcher — `tools/dispatch/test_terminals.py`.

The code is our own; the libraries `libc`, `serde_json`, `vt100`, `vte` are MIT or Apache-2.0. From Orca (MIT) only the idea of the state rules was taken.
