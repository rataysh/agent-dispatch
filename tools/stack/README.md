# stack — connecting a project to its stack

A stack is the rules, skills, agents and hooks shared by all projects on one technology ([stacks/](../../stacks/README.md)).

| Command | What it does |
| --- | --- |
| `tools/stack/stack link <project>` | links in `projects/<project>/.claude/` by the `kind` of its `PROJECT.md`; removes extra links into `stacks/`, doesn't touch the project's own files. Can be repeated |
| `tools/stack/stack check` | all projects of this copy are connected; otherwise a list and code 1 |

A new project generator belongs to the stack or its set; it puts the links itself.

`stacks/<stack>/stack.json` (optional) — what the technology leaves in a project: a marker folder, generated folders, cache, a mark in a sparse copy, files that have no place in git. The format is in the header of `traits.py`; `worktree`, `worktree-gc` and `repo-hygiene` read it.

`link` refuses if the project has its own `.claude/settings.json`: it would hide the stack's hooks.

Checks: `python3 -B -m unittest discover tools/stack` (no network; there too — rules reach the session through the `stacks/rules.py` hook, a broken copy does not stop a chat).
