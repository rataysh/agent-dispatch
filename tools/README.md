# Tools

Common scripts of the agents. Tools of one project live in `projects/<project>/tools/`. Each is a folder `tools/<name>/` with a README and tests; Python standard library only. A bug of a script itself is fixed by the `script-failure-fix` skill.

| Tool | Purpose |
| --- | --- |
| [dispatch](dispatch/README.md) | the dispatcher: launching agents in separate terminals, statuses, "Waiting for you" with numbers, "go" consents, the merge queue into `main` with checks, waking the chat |
| [agent-term](agent-term/README.md) | your own terminal host for agents |
| [agent-hooks](agent-hooks/README.md) | hooks: what is forbidden to agents and the dispatcher chat, where settings come from, the disk and load check before a launch |
| [worktree](worktree/README.md) | a sparse copy of the repository for one project |
| [worktree-gc](worktree-gc/README.md) | cleanup of copies with nothing to lose |
| [stack](stack/README.md) | connects a project to the rules of its technology |
| [repo-hygiene](repo-hygiene/README.md) | repository cleanliness: broken links, long files, tools without tests |
| [all-tests](all-tests/README.md) | every test of the repository with one honest answer: red when one file is red, when none was found, when a file ran nothing |
| [replace](replace/README.md) | an exact replacement in a file: the old text must be there exactly once, otherwise nothing changes |
| [fetch](fetch/README.md) | public pages for a researcher: robots.txt first, an honest signature, a pause, the list of sources |
| [retro](retro/README.md) | review of chats over a period: where agents lost time and made mistakes |
| [english](english/README.md) | for those who change this repository itself: git hooks that keep everything in English; off in your folder |
| [lab-doctor](lab-doctor/README.md) | what this machine can do; read only |
| [plugin](plugin/README.md) | builds the plugin for Claude Code and Codex from this repository |
