---
kind: hub                 # the workshop itself: rules, hooks, tools, dispatcher
strictness: prototype
validate: false
publish: none
checks: python3 -B tools/all-tests/run.py && python3 -B tools/repo-hygiene/check.py   # every test file in a process of its own, then cleanliness
reviewer: codex
skills_off: []
sparse_extra: []
---

# Workshop — rules, hooks, tools and the dispatcher of all projects

**What it is:** dispatcher → project lead → worker. Here is what is common to all; project code is in `projects/`.

**Done means:** tests of hooks and tools are green, `repo-hygiene` without errors, a new rule is held by code, not memory.

**Never:** change project rules from a workshop task; bypass hooks; carry over an owner's decision without a date.

**Escalate:** a change of process that the owner would notice; deleting documents with the owner's decisions.

**Rules:** the root `CLAUDE.md`.
