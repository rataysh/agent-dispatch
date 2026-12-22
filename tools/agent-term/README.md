# agent-term — your own terminal host for agents

A replacement for Orca in the dispatcher, used when `hub.json` has `"terminals": "own"` (this is what the published `agent-dispatch` sets); with `orca` or without the key — Orca. Repeats the six Orca commands that `tools/dispatch` uses, with the same JSON.

## How to turn it on

One launch: `UML_TERMINALS=own tools/dispatch/dispatch start …`. All: `"terminals": "own"` in `hub.json`.

The program builds itself at the first such launch (Rust 1.78+, ≈ 15 s, network needed once); ahead of time — `python3 tools/dispatch/terminals.py build`. The error says what is missing. After the sources are updated it rebuilds at the next launch when no terminals of your own are left: the program does not change under live ones.

## Commands

| Command | What it does |
| --- | --- |
| `dispatch attach <run>` or `agent-term attach <handle>` | a human window: the screen is visible, the past is in the window's scrollback, you can type; Ctrl-] detaches, the agent goes on |
| `agent-term list` | who is running and what they are doing |
| `terminal create \| list \| send \| read \| close`, `agent list` | for the dispatcher, the reply is JSON |
| `hook` | a Claude Code hook event from stdin; silent outside its own terminal |

The dispatcher keeps the terminals in `<workshop state>/terms`; by hand — `AGENT_TERM_DIR=<that folder>`.

## How it works

- **One holder process per terminal**, no common server. A holder crashed — one terminal is lost; the next `list` command stops its agent and writes to `agent-term.log`.
- **State** — `working`, `waiting`, `done`; no events — `unknown`, we don't guess from the screen (`src/state.rs`):
  - Claude — from its hooks;
  - Codex and Antigravity — from their own messages to the terminal, [OSC 7501](https://superlogical.com/rex/docs/build/program-status) (`src/status.rs`). Hooks are worse for this: in Codex they have to be approved separately, Antigravity has no "waiting for an answer" event. Antigravity first asks whether the terminal understands such messages, so agent-term answers.
  - What Codex does not report: a question it asked without interrupting the turn ("? 1 question") stays `working` with it. A permission window it does report. The brief asks Codex not to ask in a window, and the dispatcher notices a long silence itself.
- **Access** — the folder 0700, the socket 0600, the holder checks the user. No network port.
- **History** — up to 2000 lines per terminal (≈ 10 MB at width 160), old ones are pushed out. `terminal read --limit N` gives it together with the screen, `--screen` — only the screen. A full-screen program scrolls it itself, so in `own` mode Claude and Codex are started in the ordinary view (`tui: default`, `--no-alt-screen`), not full-screen. On a window width change lines are rewrapped; Claude may then print a few lines a second time.
- **Closing** — a polite signal to the whole process tree, after 5 s a hard one. It will not find what the agent itself detached from itself earlier.
- The agent's **environment** is clean: Orca panel variables and another Claude session's variables do not carry over; PATH is assembled by a login shell.

What is missing: a window with tabs, a phone, recovery after a reboot, Windows. Linux is not verified.

## How it differs from Orca

- **Memory:** ≈ 3 MB per terminal, with full history ≈ 13 MB, without the agents themselves.
- **No window with all agents and no access from the phone:** instead `agent-term list` and `dispatch attach`.
- **A Codex question** asked without stopping the turn is not visible (see "State").

## What was verified

- macOS, live agents:
  - Claude Code — a turn, a question on screen, an answer, Escape, a human attaching, an emergency stop of the holder;
  - Codex 0.178 — launch, brief, permission window, answer, interrupted turn, exit;
  - Antigravity 1.6.1 — launch, brief, question on screen, answer, end of turn;
  - history in all three — 90–100 lines in a row without losses.
- Not verified: Linux, work for many days in a row.

## Checks

`python3 -m unittest discover tools/agent-term` — builds the program, runs the Rust rules and the whole path on stubs (≈ 12 s). The link with the dispatcher — `tools/dispatch/test_terminals.py`.

The code is our own; the libraries `libc`, `serde_json`, `vt100`, `vte` are MIT or Apache-2.0. From Orca (MIT) only the idea of the state rules was taken.
