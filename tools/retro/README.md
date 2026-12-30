# retro

Finds in agents' chats the places where time was lost and the places where things went well. Only Python 3: no AI and no network, chats are only read. The [retro](../../.claude/skills/retro/SKILL.md) skill does the review and the owner's page on the command "review the week"; there is no schedule.

## Commands

```bash
python3 tools/retro/retro.py scan                       # 7 days; also --days 3, --since 2026-12-11 --until 2026-12-15
python3 tools/retro/retro.py show 1a2b3c4d:881          # surroundings of a place; up to 25 places per call, --around N
python3 tools/retro/retro.py cost                       # tokens of the current chat; you may give a session id
python3 tools/retro/retro.py page report.json out.html  # page for the owner: up to 7 problems and 3 wins
python3 -m unittest discover tools/retro                # tests
```

A place is `<chat>:<line>`, for a subagent `<chat>/<subagent>:<line>`; `show` prints the full file path. `scan` keeps its output within `--max-chars` (24 000 characters), skips the current chat.

## What it reads

`~/.claude/projects/**/*.jsonl` and `~/.codex/sessions/**/rollout-*.jsonl` (without its reviewer of permissions) from the workshop's folders: the main copy, its worktrees and the sparse copies folder (`tools/dispatch/workshop.py`). Other projects and the dispatcher's probes (`probe*`) are not opened. The period is by record time. Copies of records in continued chats and repeats of one model reply count once.

**The owner's words** are a person's messages without service inserts and free answers to questions. Agents' tasks, notifications, compaction summaries and agents' letters are not. In a lead's chat (begins with the words of a start in the workshop's languages, or in any language with the path of a brief, `…/briefs/<run>.md`) the dispatcher writes, so there are no owner's words there.

## What it marks

| Kind | How the price is counted |
| --- | --- |
| correction | the agent's work from the owner's previous message to the displeasure or a repeated request |
| wait | a call of 2 minutes or more; parallel ones once. "Long work" weighs less: it is more often useful |
| refusal | a hook or a permission check: until the first success of the same job; you see what the agent did after |
| series, error | from the error to the first success of the same job; identical errors of different chats together |
| manual work | an identical long command line in three or more chats; project files don't count |
| went well | delivered (`dispatch merge`, `git push`), work not sent back, no more expensive than 80 % of the median of similar ones |

Order — lost minutes × weight × (1 + log₂ of the number of chats), no more than three of one kind in "The main things".

## What it does not see

- How much of a long command went on someone else's lock and how much on work; whether a call waited for the owner's permission.
- Idle time between turns: the agent ended its turn and waits for a background task or an answer.
- Words the owner typed right into a lead's chat: they cannot be told from the dispatcher's.
- Displeasure without recognisable words; a calm new request sometimes lands in corrections.
- An error the agent did not notice, and Antigravity chats.

Fixes chosen last time are in `<state>/retro/fixes.json`; `scan` prints how many times the sign was met before and after.

Files: `chats.py` (reading), `codex.py` (the same for Codex), `signs.py` (signs in text), `moments.py` (moments), `spend.py` (spending and wins), `fixes.py`, `report.py` (output), `page.py` (the page), `tools/dispatch/redact.py` (secrets, e-mail, phones, internal addresses, home folder).
