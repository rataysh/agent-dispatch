# After the installation: the summary for the person

The installing agent prints this in the person's language, with the real folder instead of `~/my-hub`.

**Installed: `~/my-hub`.** From now on you write to one chat.

1. **Open the chat:** `cd ~/my-hub && claude` in a terminal, or this folder in the Code tab of the desktop app. First message: `/dispatch`.
2. **Then write as usual:** "in demo, do projects/demo/docs/first-task.md", "what is running?". Questions come with numbers; answer `go 1` or in your own words.
3. **Several projects at once:** every task gets its own agent and its own copy of the files, so they do not get in each other's way.
4. **From the phone:** type `/remote-control` in this chat, then open the Claude app or claude.ai/code. The computer stays on and the chat stays open. On Team and Enterprise an owner must allow it first.
5. **Limits:** your usual subscription, no separate key. Agents in parallel use it up faster.
6. **Watch:** ask the chat, or `tools/dispatch/dispatch status`. An agent's screen: `tools/dispatch/dispatch attach <run>`, leave with Ctrl-].
7. **In Codex instead:** `cd ~/my-hub && codex`, write "you are the dispatcher". Works for one person, still being tested. It does not wake up by itself: ask "what is new?". It has none of our guards.
8. **Merging:** finished work of the hub goes into its `main` by itself, unless you say "show me first".
9. **If you connect your own repository:** only a branch is pushed; you open the pull request.
10. **Not tested:** in the desktop app the chat may not wake up by itself when an agent finishes. Ask it "what is new?".
11. **Remove:** tell the chat "remove this as README says".
