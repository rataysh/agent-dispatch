// The dispatcher's chat is compacted before its prompt cache expires already from 100 thousand tokens, not from the 200 thousand of Claude Code.
// Claude Code does it itself; here is only its number, and only in the process of this one chat: a settings file would change every chat of the folder.
// Agents get the same number at their start (own_settings.IDLE).
import type { EngineInterface, Register } from 'claude-code'

const FROM = '100000' // the lowest Claude Code takes
let ours = false // a reload of the plugin forgets it: then the number stays in this chat until it is closed

async function settle($: EngineInterface): Promise<void> {
  try {
    const asked = await $.process.run(['sh', `${$.plugin.root}/hooks/hook.sh`, 'mine'], {
      env: await $.process.hookEnv(),
      stdin: JSON.stringify({ session_id: await $.session.id() }),
      timeoutMs: 5000,
    })
    const mine = asked.exitCode === 0 && asked.stdout.trim() === 'mine'
    if (mine === ours) return
    if (mine && (await $.env.get('CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS'))) return // the person's own number
    await $.env.set('CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS', mine ? FROM : undefined)
    ours = mine
  } catch {
    // never gets in the way of the chat
  }
}

export const register: Register = (on) => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await settle($)
    return started
  })
  // the role is given and taken by words in the middle of a chat, so it is looked at each time the chat falls silent
  on('turn.complete', async ($, e, next) => {
    const done = await next(e)
    if (e.agentId === undefined) await settle($)
    return done
  })
}
