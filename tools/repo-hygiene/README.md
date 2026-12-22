# repo-hygiene

A repository cleanliness check in seconds: stale documents, broken links, junk files, module map. Understands projects with their own `projects/<name>/docs/`, `Design/References/` and `CLAUDE.md`. Only Python 3 and `git`, no LLM. Run by the lead at the end of a task and by `dispatch merge` before a merge; not connected to hooks or CI.

## Commands

- `python3 tools/repo-hygiene/check.py [--base <ref>] [--merge]` — prints the sections "errors" and "review", a line is `code · path · what to do`. Exit 1 if there are errors, otherwise 0. `--base` turns on `module-touched` notices by `git diff --name-only <base>...HEAD`. `--merge` changes nothing: `dispatch merge` passes it.
- A sparse copy: files that are not on disk because of sparse-checkout count as existing for links, their content is not checked. An ordinary deleted file is missing, as before.
- `python3 tools/repo-hygiene/check.py map` — prints the table `| Module | What is here |` from the first lines of all nested `CLAUDE.md` (at the top and in `projects/*`). The root `CLAUDE.md` has no table: it has one map line `**Map:** [tools](tools/README.md) · …` (the word may be in any language), and `map` checks that it is there.
- `--project-repo` — the `--root` root is not the workshop but a project repository: the root `CLAUDE.md` map is not needed, stacks are this workshop's, there are no deferrals (`deferred.txt`).
- For tests: `--root <dir>` (otherwise `git rev-parse --show-toplevel`).
- Tests: `python3 -m unittest discover tools/repo-hygiene`.

## Finding codes

| Code | What it means |
| --- | --- |
| `map` | the root `CLAUDE.md` has no map line `**Map:** [tools](tools/README.md) · …` or the old table between the `repo-map` markers remains |
| `module-desc` | a nested `CLAUDE.md` is longer than 40 lines or its first line is not `# <folder path> — <description>` |
| `ref-name` | in `Design/References/` (and `projects/*/Design/References/`) a name with proposal, candidate, attempt, variant, retry |
| `broken-link` | a relative markdown link leads nowhere (outside `work/`) |
| `stale-phrase` | "Current candidate" (and the `stale` phrases of the words files) in `.md` outside `work/` |
| `stack-junk` | a file in git that has no place there by `junk` in `stacks/<stack>/stack.json` |
| `old-epic` | git has a folder `work/<date>-…`: tasks live in dispatcher runs, it can come back only with an old branch |
| `long-file` | a file `*.js`, `*.mjs`, `*.cs`, `*.py` longer than 300 lines; outside the check `dist/`, `node_modules/`, `Library/`, `Temp/`, `Builds/`, `Assets/Plugins/`, `*.min.js` |
| `untested-tool` | `tools/<x>/` or `projects/*/tools/<x>/` has a script (`.py`, `.mjs`, `.js`, `.sh`, shebang) but no test: `test_*.py`, `*_test.py`, `*.test.mjs`, `*.test.js`, `selftest*.py` at any depth |
| `problem-file` | `work/problems/*.md` is not named `<YYYY-MM-DD>-<role>-<short>.md` or has no "Protection" (bold, with a colon or as a heading) |
| `module-touched` | a notice: with `--base` the module's files changed but its `CLAUDE.md` did not |

## Deferred paths

`deferred.txt` (common tools) and `projects/deferred.txt` (projects of this workshop) — patterns one per line, `#` is a comment. `<glob>` defers all findings of a path, `<code>:<glob>` (e.g. `long-file:tools/x/big.py`) — only findings with this code. Deferred ones go to "review" and don't affect the exit code. The first has the long files of `tools/dispatch` and `tools/worktree-gc`, old debt.

Files: `check.py` (CLI), `checks.py` (checks are pure functions of a file list), `code_checks.py` (code length, tool tests, problem journal), `repo_map.py` (the map), `test_check.py`, `test_code_checks.py`, `test_merge_mode.py`.
