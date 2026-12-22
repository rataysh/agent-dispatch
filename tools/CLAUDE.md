# tools — the agents' common scripts: hooks, dispatcher, copies, repository cleanliness, chat review

The table of tools is in [README.md](README.md); each tool has its own `README.md`. A project's tools are in `projects/<project>/tools/`.

- Every script is covered by tests; a new script comes with tests and a line in the README.
- A script failed from its own bug — skill `script-failure-fix` (red test → fix → green), don't work around.
