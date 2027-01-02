# Changelog

What changes for the person who uses the plugin. The newest is first.

## 0.9.10

- **The second Mac wrote gigabytes to its disk.** After its first task the helper never paused again and wrote its state many times a second. Now it does so only when something changes.
- Right after a Mac wakes up a start is no longer refused because of a load that is already over.
- Tailscale addresses are hidden on an agent's screen too, and the login before an address.
- A short heavy job (`machine.py run --short`) goes before long ones that wait, one between two of them. A refusal of heavy work says that nothing of the command was run; a folder named `blender` is no longer taken for the program.
- An item of a backlog with `due: YYYY-MM-DD` appears on the page and in `dispatch backlog` when the day has passed.
- Reports and records a task names (`reports/<name>.md`) reach the agent with their full path; a researcher may open exactly those, and the start warns about what it will not see. For a task on your second Mac their text is sent there with the task.
- After a merge the answer says that your own folder is up to date; agents used to report that it was not.
- A Claude agent that works in a copy, or in an ordinary folder, has a place for working files that is deleted together with its copy. `dispatch status` names big folders nobody deletes; nothing that is there already is removed.
- `fetch`: a page of JSON was replaced by the tool's own record while the answer was "ok".

## 0.9.9

- **The second Mac could leave for good when a task on it was closed.** If an agent there had run `dispatch machines`, the helper's process and its login item were tied to that agent's own copy of the tool; closing the task removed the copy, and the helper switched itself off without a word. Now it always runs from the permanent copy, and if its code is removed under it, it goes on from there. Is yours silent now? Once there, in the Terminal: `dispatch machines`.
- A second Mac that is on, but does not answer an ordinary ping (a firewall, Tailscale's access rules), is no longer called asleep: Tailscale itself is asked too.
- When the helper does leave, the reason and the time are written on that Mac, in `assist/left.json` of the state folder.

## 0.9.8

- **The second Mac used the wrong key.** If its ssh config or agent held another key of yours for the main Mac, that one could be used instead of the link's key: an ordinary shell answered and the connection stood still ("usage: link source_file target_file"). Now only the link's key is ever used, and an answer that is not the dispatcher's is said in plain words.
- The second Mac connects by itself after you sign in, after a crash and after an update: no chat has to be open there. macOS shows a new login item, and may ask once whether python3 may open Documents: Allow. `dispatch off`, `dispatch machines leave` and removing the plugin take the job away (with Codex: `dispatch machines leave` first).
- The second Mac updates itself when the main one has a newer version, from the place you installed the plugin from; it waits until no agent works there. At once: `dispatch machines update`. `dispatch machines` shows the version of both.
- A silent second Mac: the dispatcher names the likely reason and one step.
- An update that was cut off in the middle is finished at the next start.
- `dispatch file` keeps the folders of the agent's copy: `a/x.json` and `k/x.json` no longer overwrite each other.
- The second Mac has to be updated to this version by hand once more; from then on it does it itself. Installed for Codex — update that one by hand as before.

## 0.9.7

- `dispatch screen <run>`: what is on an agent's screen, only reading, also for an agent on the second Mac. Before, an agent that stood at a question there could be looked at only there.
- Keys, tokens and e-mails from a screen are hidden, in the dispatcher's events too. The question of a Codex window is now read in the event itself.
- `dispatch file <run> <path>`: a small finished file, a picture for example, comes from an agent's copy without git, also from the second Mac: up to 8 MB, 40 MB for a run.
- Codex of any role can write its own report, and its brief says where. Before, the sandbox refused a lead and a worker, and the dispatcher had only the status.
- A researcher of Gemini or Codex can write its list of sources; before, the sandbox refused. Still closed: everything else.
- With two Macs update both: the files and the screen of an agent that works need the new version on the second one, the screen of one that waits only on the main one.

## 0.9.6

- `dispatch machines check` no longer promises that a Mac with FileVault starts by itself after a power failure: it turns on, but waits for the password, and no agent works until a person types it.

## 0.9.5

- Other examples in the hint of `--link` and in the tests. Nothing else changes.

## 0.9.4

- The dispatcher's chat, too, is compacted before its prompt cache expires already from 100 thousand tokens, in the terminal and in the desktop app. Claude Code does it itself; the plugin gives its number to this one chat, your other chats stay as they were. Your own `CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS` stays. An open chat gets it after `/reload-plugins` or a restart.

## 0.9.3

- A Claude agent that waits is compacted before its prompt cache expires already from 100 thousand tokens of talk; Claude Code itself does it from 200 thousand. Waking an agent whose cache has expired writes the whole talk to the cache again. Your own `CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS` stays as you set it. Agents already running keep the old number.
- `dispatch tokens --pauses`: how often an agent was woken after a long pause, how much of the talk was written to the cache again and why. By role, only sums. Claude Code only.
- A researcher can run `dispatch tokens --by-run`: before, it was told that the journals are closed.

## 0.9.2

- `dispatch tokens --by-run`: how many tokens the dispatcher spent, how many each lead together with its helpers, and all other chats in one line. Still only sums: a run is named by its identifier, there are no texts and no names of chats.

## 0.9.1

- Moving the dispatcher to another Mac: the guide no longer advises to copy the whole disk. Programs are installed anew, projects are cloned, and only what the work needs is carried over: the state, the personal folder, keys. It says what to leave behind and why. [The guide](tools/dispatch/MACHINES.md).

## 0.9.0

- Two Macs, one dispatcher. The main one has the chat, the questions and the board; a second one takes agents when the main one is busy, or a render while another runs. Its agents, questions and reports look the same as those here. Set up once: [the guide](tools/dispatch/MACHINES.md).
- `dispatch start --on <name>` picks the Mac, `--heavy` marks a render or a build. `dispatch machines` shows who is connected.
- `dispatch machines check` says whether a Mac is ready for a move of the dispatcher: programs, disk, sleep, work that is only there. It only looks.
- The second Mac opens the connection itself, with a key that can do nothing else. Nobody connects to it from outside.
- With one Mac nothing changes.

## 0.8.0

- One rule for load and heat together. A new agent and heavy work ask the same place whether they may start; what happens on a warm, hot and critical Mac is a table you can change without touching code: `python3 tools/dispatch/machine.py rules`.
- A hot Mac (two minutes in a row): no new agents and no new heavy work, and a render that can go on from a ready frame pauses between frames. After a minute of normal everything goes on by itself. Critical: the same at once, and a loud line on the board. Builds and your own programs are never cut off.
- An agent that cannot start now is no longer refused: it waits in a queue and starts by itself. `dispatch queue` shows who waits, `--drop N` takes one away.
- Agents run one heavy job at a time on the whole computer. A crashed one does not hold the place.
- The board always has a line about the computer: load, heat, what heavy work runs, who waits and for what.
- `heat.py wait` is gone, `machine.py run` is in its place. The board has new words: in a translated board they are in English until you translate them (`dispatch page --labels`).

## 0.7.3

- On a Mac the dispatcher keeps a journal of heat: when the Mac became warm or hot, when it cooled down, and which heavy program ran then, with its task. `python3 tools/dispatch/heat.py log` prints it. No administrator rights, nothing to install.
- While the Mac is warm, agents start no new heavy work (Blender, Unity builds, neural upscaling): it waits until the Mac has been normal for a minute. Light work goes on, and what already runs is not touched. The board says that it waits, which task, and until when at the latest.
- The wait is 30 minutes at most. After that a warm Mac starts the work anyway; a hot one does not, and the agent tries again later.

## 0.7.2

- On a Mac a Claude researcher cannot open the recorded chats of other agents, nor yours, even from a script of its own: the system refuses. Before, only a command that named such a file was stopped. Its own chat and a chat its task names stay open; leads, workers and the dispatcher are not affected.
- A Claude researcher loads pages of outside sites with one command that reads robots.txt first and obeys it, signs honestly with a general name, pauses between requests and does not take a lost connection for a ban. Direct `curl` and `wget` to outside sites are refused to it; local addresses, web search, page reading and browsers work as before. Every address goes with its date and result to a list next to the report. A request inside a script of its own is not seen by the guard.
- `dispatch tokens`: how many tokens were spent on this computer, by day and model. Only sums, no texts and no names of chats.
- An agent whose program has ended in its terminal is called so in `dispatch status`, in the dispatcher's event and on the page. Before, it looked like an agent with a question nobody could read.
- A copy of the state folder no longer stops living agents: the terminal host took them for orphans of a crashed terminal. This part acts once the terminals open during the update are closed.

## 0.7.1

Safety, after the audits. Nothing to do on your side.

- The guards see more of what an agent's command does: a path made of several names (`T=$S/try`); code whose command is put together from pieces, in a loop or in a function of its own; a script the command has just written or one in a temporary folder; `uv run`, `uvx`, `poetry run`, `pipenv run` with any options; `… | xargs rm` over several lines; commands of Monitor, which no guard looked at before.
- A researcher does not read other agents' reports, chats and the dispatcher's records from code either.
- An agent does not change another agent's plan, nor a folder named after an agent that works now.
- `tools/replace`: the last line of a file without a line break at the end is found as often as it is there. Before, such a file could be changed in the wrong place.
- The review of chats no longer takes your message about a brief for the dispatcher's.
- An agent may push to a trial server in the temporary folder, named by its whole path: nothing leaves the computer.
- A document with the blocks of `tools/replace` is not taken for an unresolved conflict at a commit.

## 0.7.0

- One matter, one card: while an agent's question is open, a new wording updates the same card under the same number, and an answer to the old wording is not taken for a yes to the new one. A question the dispatcher can answer itself no longer reaches you. If the agent has already stopped, the answer says how to start a new one.
- The folders are settled before the start: what the task names and the agent could not change is said at once, a task about publishing gets the folder of the site, a task about a new project may make its folder. The dispatcher can open one more folder to a working agent without a restart; an agent cannot do it for itself.
- Waiting is not hanging: an agent says what it waits for and until when, and nobody hurries it. A silent one is first reminded by itself; the dispatcher is woken only if there is no answer, once.
- A problem that was written down says whether its protection is made. The ones that are not are shown in the backlog, the repeated ones first.
- Stopping an agent in an ordinary folder names the changes nobody has checked, and the next agent there is told about them.
- For agents: an exact replacement in a file that refuses when the text is not there exactly once. The report of a run has a line on what its helpers have spent. The review of chats reads Codex too and knows the starts of earlier versions.
- Guards, after an independent check of 0.6.5: a command after a program given as a heredoc is seen again, copying into an allowed folder is no longer refused, and a researcher does not get to other agents' briefs through masks and recursive searches.

## 0.6.5

- README: the first start is rewritten for a person who never used a terminal: what to have ready, what to do when `claude` or `brew` is not found, Macs with an Intel chip, which window to leave open. The board's section is called "In progress" everywhere.
- A Claude researcher no longer reads the briefs, reports and chats of other agents, only its own and what its task names. A Codex researcher may now read a plan its task names; before, its sandbox closed it.
- Agents cannot change the status, brief or report of another agent, nor remove the plugin's state folder by a slip.
- The guards see a command joined from pieces inside `python3 -c`, a program given to `python3` or `node` as a heredoc, and `nodemon --exec=…`.
- Work in an ordinary folder: the agent is told which card and checks count, and a commit it names is looked up in that folder, not in the plugin's copy.

## 0.6.4

- The board: an answer pasted into the chat takes its card off "Waiting for you" by itself. Before, a card without a number stayed until the dispatcher remembered it. Your words are kept until something came of them: the dispatcher is woken if it ends its turn without that.
- "What is waiting for me" names cards without a number too.

## 0.6.3

- The board: every web address in a card, in "In progress" and in the next steps can be pressed and opens in a new tab. A card can carry several links, each with its own name. A question with one address in it gets it as its link by itself.

## 0.6.2

- Other examples in the documents and in the messages of `dispatch page --also`.
- A card that says "nothing is needed from you" is recognised in English and in the languages of your own words files: `idle`, `idle_besides`, `idle_branch`.

## 0.6.1

- A project inside a folder Claude Code already trusts can be started; before, the plugin kept asking for a trust that Claude Code never asks about there.
- With an old Python (3.9 of macOS) the dispatcher is not appointed, and the answer says what to install. Before, it was appointed and then every command failed.
- An old git is named when a project is connected, not at the merge after all the work.
- Commands to copy work when a folder's name has a space.
- Work merged and finished in the very moment the watcher looked no longer slips by: the dispatcher is woken.
- README: a first start step by step for a person without experience, and how to come back after a restart.

## 0.6.0

Includes the internal versions 0.5.2 to 0.5.4, which were not published.

- The board has three modes, switched by a word to the dispatcher: on this computer (the default), a private page on claude.ai, or live on the phone through Tailscale. A switch closes the way that was open before.
- Another local page of yours can stand beside the board in Tailscale once you have declared it.
- Cards say why they are there and what to do; four kinds, with buttons to copy an answer or to take off what is done.
- What an agent already does stands under "In work", not among what waits for you.
- The dispatcher hands work over instead of doing it itself: a guard refuses its third look of its own for one message.

## 0.5.1

- Finished work always wakes the dispatcher, in Codex too.

## 0.5.0

- The board: a live page with what waits for you, what is in work and what is next.
