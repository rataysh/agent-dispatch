# all-tests — one honest answer about all tests

```bash
python3 tools/all-tests/run.py                       # everything, five files at a time
python3 tools/all-tests/run.py tools/fetch           # a folder or a file
```

Every test file of `.claude/hooks`, `stacks/*/{hooks,tools}` and `tools` runs in a process of its own. Code 0 only when each file ended with 0 and ran at least one test. No files found, a file that ran nothing, one that did not end in 15 minutes (`--timeout`) — code 1. The output of what failed is printed whole, the last line names the files: a cut output still says it.

Do not put a pipe or `&& true` after it: the shell then answers for the last command. That is how a red run looked green twice.

Tests: `python3 -B -m unittest discover tools/all-tests`.
