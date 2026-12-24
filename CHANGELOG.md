# Changelog

What changes for the person who uses the plugin. The newest is first.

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
