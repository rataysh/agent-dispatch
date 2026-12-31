# Two Macs, one dispatcher

For the dispatcher, who goes through it **with** the person. The main Mac has the dispatcher's chat, the questions, the board and the queue. The helper runs agents when the main one is busy, or when it is told to. Another Mac can do without this: `dispatch machines` says "works alone" and nothing is different.

Sign-ins, keys, access rules and the settings of macOS are the person's steps: you tell, they do.

## How it works

- Each Mac has the whole tool, a state folder and clones of its own. The state is **never shared** by a cloud folder or a network disk: locks, terminals and processes belong to one computer.
- The helper calls the main Mac over ssh and keeps the line. Every few seconds it hands over its runs, statuses, reports and problems and takes orders: start, message, consent, stop, merge, "show the screen", "give this file". The main Mac never connects to the helper, so a laptop needs no open door.
- The helper's process belongs to the person's own session there, so its agents see the keychain as always. macOS starts it after sign-in and again after a crash (a LaunchAgent, `agent-dispatch.link.…` in `~/Library/LaunchAgents`; in System Settings → General → Login Items it is "sh" or "python3"). After sleep the line comes back by itself. `dispatch off`, `dispatch machines leave` and removing the plugin from Claude Code take the job away; with Codex say `dispatch machines leave` before removing it. A session opened over ssh has no keychain: do not start agents that way.
- It is not the Terminal, so macOS asks once whether python3 may open Documents (Desktop, another disk) if projects are there: the person presses Allow. Until then `dispatch machines` names the project and the switch; a new Python may be asked about again.
- The key opens one command on the main Mac ([link.py](link.py)): no shell, no tunnel. Only this key is ever used, whatever other keys the ssh config and the agent of the helper hold ([ssh_line.py](ssh_line.py)). The helper can write only about its own runs.
- An agent there stands at a question: `dispatch screen <run>` on the main Mac reads its screen; to type there, `dispatch attach` on the helper. A picture or another small file that is not in git: `dispatch file <run> <path>`, up to 8 MB. Both come by the same connection.
- **Updates:** the main Mac has a newer version — the helper updates itself from the place its plugin was installed from, when no agent works there and no start or merge is under way, and connects again. At once: `dispatch machines update`. The order carries no address, no version and no code. An agent that stands at a question does not hold it up: a running agent keeps the version it began with. It did not work, or nothing newer is published yet — the next try in half an hour; `dispatch machines` shows both versions and what the update does. Installed for Codex only — by hand there. Installed for both programs — update the Codex one by hand too. A main Mac that works from a clone of the repository has no version to compare: only `dispatch machines update`.
- Work comes back through git: an agent on the helper merges as anywhere, and the main Mac then brings its own folder of the project up to date.

## Where a start goes

1. Here, if this Mac may take a new agent.
2. Busy or hot — a helper that is connected, free and has the project ready.
3. Both are busy — the queue; it begins on whichever is free first.

`--on <name>` or `--on here` names the Mac. `--heavy` marks a task that is mostly a render or a build: when the heavy place here is taken, it goes to a helper whose place is free. Always here: ordinary folders, workers and researchers that an agent starts, a start from a branch.

## When the line breaks

| What | What happens |
| --- | --- |
| The helper is silent | its agents wait or go on there; after 3 minutes the dispatcher is told once, with the likely reason (asleep or offline · on, but nobody has signed in or its process is stopped · switched off there) and one step; `status` says how old the news is. The line comes back by itself. A helper that has left on its own (`dispatch off`, `leave`, the plugin removed) wrote why into `<state>/assist/left.json` there |
| "the main computer answered, but it was not the dispatcher" | an ordinary shell answered: the line of the key in `~/.ssh/authorized_keys` on the main Mac is not the one `dispatch machines add` prints |
| An update breaks off in the middle | it is finished before the process starts again |
| An order while it is away | refused at once, "nothing was done"; a start that chose the helper by itself waits in the queue |
| An order the helper took but had not begun | begins only while the dispatcher still waits for it, never hours later |
| The helper is gone for good | `dispatch machines remove --name <name> --force`: its runs are marked stopped, their questions closed |
| The line breaks in the middle of an order | it is done at most once; `status` shows whether it was |
| The helper was restarted | its agents are gone, as on any Mac. Its process starts when the person signs in; before that nobody can reach it |
| The main Mac is broken | on the helper `dispatch machines leave`, then appoint the dispatcher there: runs that were on it stay |

A closed lid puts a laptop to sleep whatever runs. While agents work, the helper does not fall asleep by itself.

## Setting up the helper

The main Mac works already. On both the same version of the plugin, the same list of projects, their clones, sign-ins of Claude and GitHub, and trust in the folders of projects.

1. **Main:** System Settings → General → Sharing → Remote Login on, only for this user.
2. **Tailscale**, if the Macs are not always in one network: both signed in. The access rules get one more line, the helper → the main Mac, `tcp:22` and `tcp:443` (the second is the board).
3. **Helper:** `ssh-keygen -t ed25519 -f ~/.ssh/agent-dispatch-link`. The file ending in `.pub` goes to the main Mac; the other one never leaves the helper.
4. **Main:** `dispatch machines add --name <name> --key <file.pub>` prints one line; the person puts it at the end of `~/.ssh/authorized_keys` (folder 700, file 600).
5. **Helper:** once by hand `ssh -i ~/.ssh/agent-dispatch-link <user>@<address>`. The fingerprint must be the one the main Mac shows with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`; then `yes`. No shell opens: that is right, Ctrl-C.
6. **Helper:** no agents at work; `dispatch machines join --name <name> --to <user>@<address>`. Another address of the same Mac — `--to` once more, after step 5 for it too.
7. A window of macOS may ask on the helper whether python3 may open Documents: Allow. `dispatch machines` on both says "connected", on the helper also "it starts by itself after sign-in". A small task with `--on <name>` proves the rest: sign-ins, permissions, the merge.

## Moving the dispatcher to another Mac

Only what the work needs, not the whole disk. A full copy brings caches, old copies of agents and programs that are quicker to install anew, a Tailscale that believes it is the old Mac, and jobs that then run twice. `dispatch machines check` only looks: programs, disk, sleep, folders, projects with work that is only here, jobs by schedule, agents that have not finished. Run it on the old Mac before and on the new one after.

1. **Agree on the list** with the person, one place for each thing: goes to the new Mac · installed anew · stays on the old one · only on an external disk · rubbish. A second copy needs a reason: a backup of something valuable, or the helper works with it. Look at sizes and names, never into keys and private documents. `du` counts files that share their blocks (copies of agents, copies a browser makes of itself) in full: deleting them frees less than it says.
2. **New:** an account with the same short name, without Migration Assistant: the state keeps whole paths. Programs are installed anew, projects are cloned from the server.
3. **Old:** agents finish, work is merged and pushed, `dispatch off`, close the chats. A terminal does not move.
4. **Copy**, into a separate folder of the new Mac first, compare by content, then put in place without overwriting:
   - the state folder without `snapshots`, `pages`, `kept`, `terms`, `locks`, `heat`, `heavy`, `watcher.json` and the work folders of finished tasks. `kept` holds files of removed copies that were nowhere else: look at the names before you leave it behind;
   - the person's folder and ordinary folders of projects: they have no server;
   - of a cloned project only what git ignores and the work needs, a local database for example;
   - `CLAUDE.md`, `settings.json`, `skills` and `plugins` from `~/.claude`, before Claude Code is first opened there; of the chats only the dispatcher's, the rest is history.
5. **Keys** are the person's step. macOS does not open a keychain of another Mac while its file is called `login.keychain-db`; under another name it opens with the old password. Move single entries from it into the new login keychain, or sign in again.
6. **New:** sign-ins, `dispatch machines check`, power settings (no sleep, start after a power failure), `dispatch on`, the appointment, the board's mode anew, one small task. With FileVault on, the Mac does turn on after a power failure but waits for the password: no agent works until a person types it. The check says so; whether to keep FileVault is the person's decision.
7. **The switch is on on one Mac only**, until the old one has joined as a helper: two dispatchers with one copied state would do the same work twice.
8. **Jobs by schedule** (launchd) are switched off on the old Mac by the tool that made them, before the copy, and switched on on one Mac only. Which ones — `dispatch machines check`; which Mac — the person decides.
9. **Old:** `dispatch page --mode local`, then "Setting up the helper", and `dispatch on`. Nothing is deleted there until the new Mac has worked for a week; then a list with sizes and where the other copy is, and the person's yes.

If the whole disk was copied with Migration Assistant after all: [take Tailscale off completely and install it anew](https://tailscale.com/docs/reference/troubleshooting/network-configuration/multiple-devices-same-100-x-ip-address) before both Macs are in the network, and mind step 8.

**The way back**, as long as nothing on the old Mac was deleted: `dispatch off` on the new one; on the old one `dispatch machines leave` if it has joined, `dispatch on`, the appointment. Its state is that of the day of the move; what was merged since is in git (`git pull` in the projects).

## The chat and the board from the other Mac and the phone

- **Chat:** Remote Control of Claude Code. In the dispatcher's chat `/remote-control`, or for every chat `/config` → "Enable Remote Control for all sessions". It appears on claude.ai/code and in the Claude app under the same account. The chat keeps running on the main Mac: that one must be awake with the terminal open. [How it works](https://code.claude.com/docs/en/remote-control).
- **Board:** the mode `tailscale`, [TAILSCALE.md](TAILSCALE.md): one link for the phone and the other Mac.
