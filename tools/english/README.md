# english — this repository is in English only

Finds Cyrillic letters in files, file names and commit messages. It guards the repository of the tool itself, for those who change it. In your own installed folder nothing turns it on: write tasks, cards and answers in any language.

- **Turn it on in a clone where you change the tool:** `git config core.hooksPath tools/english/hooks`. A commit or a push with a finding is refused; the message names the file and the line.
- **Without the hooks** nothing is checked by itself: GitHub does not run it on a push or a pull request. The whole history is checked before the maintainer publishes a version.
- **By hand:** `python3 tools/english/check.py commits HEAD` — the whole history. The same on GitHub: `gh workflow run english.yml`.

Tests: `python3 -m unittest discover tools/english`.
