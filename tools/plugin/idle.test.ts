import { expect, mock, test } from 'claude-code/testing'

const NAME = 'CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS'

/** What stands under the plugin: hook.sh answers `mine` while role.mine, env.set goes into the list. */
function world(on, variables: Record<string, string>) {
  const role = { mine: true, broken: false }
  const written: (string | undefined)[] = []
  mock.env(on, variables)
  on('env.set', (_, e) => {
    if (e.name === NAME) written.push(e.value)
    return { value: {} }
  })
  on('session.id', () => ({ value: 'S1' }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', (_, e) => {
    if (role.broken) throw new Error('no shell')
    const asked = e.argv[1].endsWith('/hooks/hook.sh') && e.argv[2] === 'mine' && JSON.parse(e.init?.stdin ?? e.stdin).session_id === 'S1'
    return { value: { exitCode: 0, stdout: role.mine && asked ? 'mine\n' : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('turn.complete', () => ({ text: 'ok' }))
  return { role, written }
}

const start = ($) => $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
const turn = ($, more = {}) => $.turn.complete({ reason: 'answer', answer: 'ok', turnId: 't', durationMs: 1, ...more })

test('the dispatcher gets the number once and gives it back with the role', async ($, on) => {
  const { role, written } = world(on, {})
  await start($)
  expect(written).toEqual(['100000'])
  await turn($)
  expect(written).toEqual(['100000'])
  role.mine = false
  await turn($, { agentId: 'helper' })
  expect(written).toEqual(['100000'])
  await turn($)
  expect(written).toEqual(['100000', undefined])
})

test('an ordinary chat is not touched until it is appointed', async ($, on) => {
  const { role, written } = world(on, {})
  role.mine = false
  await start($)
  await turn($)
  expect(written).toEqual([])
  role.mine = true
  await turn($)
  expect(written).toEqual(['100000'])
})

test('the number of the person stays', async ($, on) => {
  const { role, written } = world(on, { [NAME]: '150000' })
  await start($)
  role.mine = false
  await turn($)
  expect(written).toEqual([])
})

test('a failure does not reach the chat', async ($, on) => {
  const { role, written } = world(on, {})
  role.broken = true
  await start($)
  expect((await turn($)).text).toBe('ok')
  expect(written).toEqual([])
})
