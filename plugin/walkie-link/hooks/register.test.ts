// The plugin inside a Claude Code session, against a walkie of the test's own: run with `claude plugin test
// plugin/walkie-link`. The fake walkie checks that every request is signed under the token (the token itself never on
// the wire) and signs every answer, as walkie/link.py does; `unsigned` in its script is someone else on the port.
import { expect, mock, test } from 'claude-code/testing'
import { sha, sign } from './sign.mjs'

type Asked = { method: string; path: string; session: string; token: string; signed: boolean; body: Record<string, unknown> }
type Scripted = { status: number; body?: Record<string, unknown>; again?: string; unsigned?: boolean }
type Hook = (...input: any[]) => unknown
type TestOn = (event: any, hook: Hook) => unknown

const TOKEN = 't'.repeat(64)
const HOME = 'C:/Users/u/.walkie'
const PANEL = { USERPROFILE: 'C:/Users/u', CLAUDE_CODE_ENTRYPOINT: 'claude-vscode' }
const START = { cwd: 'C:/work/api', surface: null, isInteractive: false } as const
const TASK = { id: 'c1', kind: 'task', text: 'run the tests again', args: '' }

/** walkie as the plugin meets it: `/link/next` answered from the script, then «off» (503). All that was asked is kept. */
function walkie(on: TestOn, script: Scripted[], port = '47614') {
  const asked: Asked[] = []
  on('http.fetch', async (_: unknown, e: { url: string; init?: { method?: string; headers?: Record<string, string>; body?: string } }) => {
    const url = new URL(e.url)
    expect(url.port).toBe(port)
    const init = e.init ?? {}
    const sent = init.headers ?? {}
    const method = init.method ?? 'GET'
    const who = sent['x-walkie-session'] ?? ''
    const nonce = sent['x-walkie-nonce'] ?? ''
    const expected = await sign(TOKEN, [method, url.pathname, who, sent['x-walkie-ts'] ?? '', nonce, await sha(init.body ?? '')])
    asked.push({ method, path: url.pathname, session: who, token: sent.authorization ?? '',
      signed: sent.authorization === `Walkie ${expected}`, body: init.body === undefined ? {} : JSON.parse(init.body) })
    const answer: Scripted = url.pathname === '/link/next' ? (script.shift() ?? { status: 503 }) : { status: 200, body: { ok: true } }
    const text = answer.body === undefined ? '' : JSON.stringify(answer.body)
    const headers: Record<string, string> = answer.again === undefined ? {} : { 'x-walkie-again-ms': answer.again }
    if (!answer.unsigned) headers['x-walkie-proof'] = await sign(TOKEN, ['walkie', nonce, String(answer.status), await sha(text)])
    return { value: { status: answer.status, ok: answer.status >= 200 && answer.status < 300, headers, text } }
  })
  on('fs.read', (_: unknown, e: { path: string }) => {
    const path = e.path.replace(/\\/g, '/') // the engine may hand the path on in either form
    if (path.endsWith(`${HOME}/link.token`.slice(2))) return { value: `${TOKEN}\n` }
    if (path.endsWith(`${HOME}/link.port`.slice(2))) return { value: `${port}\n` }
    throw new Error(`no such file: ${e.path}`)
  })
  on('session.id', () => ({ value: 's1' }))
  on('session.cwd', () => ({ value: START.cwd }))
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('session.end', (_: unknown, e: { sessionId: string }) => ({ sessionId: e.sessionId }))
  on('turn.start', (_: unknown, e: { turnId: string }) => ({ turnId: e.turnId }))
  on('turn.complete', (_: unknown, e: { answer: string }) => ({ text: e.answer }))
  const told = (path: string) => asked.filter((one) => one.path === path).map((one) => one.body)
  return { asked, told, paths: () => asked.map((one) => one.path) }
}

test('a run with no person at it never calls walkie', async ($, on) => {
  mock.env(on, { USERPROFILE: 'C:/Users/u' })
  const clock = mock.clock(on)
  const heard = walkie(on, [])
  await $.session.start(START)
  await clock.advance(60_000)
  expect(heard.asked).toEqual([])
})

test('WALKIE_LINK=0 keeps even a tab of the VS Code panel off the link', async ($, on) => {
  mock.env(on, { ...PANEL, WALKIE_LINK: '0' })
  const clock = mock.clock(on)
  const heard = walkie(on, [])
  await $.session.start(START)
  await clock.advance(60_000)
  expect(heard.asked).toEqual([])
})

test('a new session says hello with its folder, signed, on the port walkie wrote down', async ($, on) => {
  mock.env(on, PANEL)
  const clock = mock.clock(on)
  const heard = walkie(on, [{ status: 409 }], '47615')
  await $.session.start(START)
  await clock.settle()
  expect(heard.paths()).toEqual(['/link/next', '/link/hello', '/link/next'])
  expect(heard.told('/link/hello')).toEqual([{ cwd: 'C:/work/api', running: null }])
  expect(heard.asked.every((one) => one.signed && one.session === 's1' && !one.token.includes(TOKEN))).toBe(true)
})

test('an answer without walkie\'s proof is not obeyed: someone else is on the port', async ($, on) => {
  mock.env(on, PANEL)
  const clock = mock.clock(on)
  const heard = walkie(on, [{ status: 200, body: TASK, unsigned: true }])
  const submitted: string[] = []
  on('prompt.submit', (_, e) => {
    submitted.push(e.text)
    return { text: e.text }
  })
  await $.session.start(START)
  await clock.settle()
  expect(heard.paths()).toEqual(['/link/next']) // asked — and took nothing from the answer
  expect(submitted).toEqual([])
  expect(heard.told('/link/result')).toEqual([])
})

test('a task goes in as your own words and is reported as started', async ($, on) => {
  mock.env(on, PANEL)
  const clock = mock.clock(on)
  const heard = walkie(on, [{ status: 200, body: TASK }])
  const submitted: Array<{ text: string; origin: unknown }> = []
  on('prompt.submit', (_, e) => {
    submitted.push({ text: e.text, origin: e.origin })
    return { text: e.text }
  })
  await $.session.start(START)
  await clock.settle()
  expect(submitted).toEqual([{ text: TASK.text, origin: { kind: 'plugin', name: 'walkie-link', asUser: true } }])
  expect(heard.told('/link/result')).toEqual([{ id: 'c1', ok: true, detail: 'started' }])
})

test('a task behind a running turn is reported as queued, then as started', async ($, on) => {
  mock.env(on, PANEL)
  const clock = mock.clock(on)
  const heard = walkie(on, [{ status: 503 }, { status: 200, body: TASK }])
  on('prompt.submit', async (_, e) => {
    await clock.sleep(60_000) // the turn under way ends a minute later
    return { text: e.text }
  })
  await $.session.start(START)
  await $.turn.start({ text: 'go', turnId: 't1' })
  await clock.advance(15_000)
  await clock.advance(2_500)
  expect(heard.told('/link/result')).toEqual([{ id: 'c1', ok: true, detail: 'queued' }])
  await clock.advance(60_000)
  expect(heard.told('/link/event')).toEqual([{ kind: 'turn_start', turnId: 't1' }, { kind: 'started', id: 'c1', reason: '' }])
})

test('stop ends the turn under way', async ($, on) => {
  mock.env(on, PANEL)
  const clock = mock.clock(on)
  const heard = walkie(on, [{ status: 200, body: { id: 'c2', kind: 'abort', text: '', args: '' } }])
  const aborted: string[] = []
  on('turn.abort', (_, e) => {
    aborted.push(e.turnId)
    return { value: undefined }
  })
  await $.session.start(START)
  await $.turn.start({ text: 'go', turnId: 't1' })
  await clock.settle()
  expect(aborted).toEqual(['t1'])
  expect(heard.told('/link/result')).toEqual([{ id: 'c2', ok: true, detail: '' }])
})

test('a stop with no turn under way is answered as not done', async ($, on) => {
  mock.env(on, PANEL)
  const clock = mock.clock(on)
  const heard = walkie(on, [{ status: 200, body: { id: 'c2', kind: 'abort', text: '', args: '' } }])
  await $.session.start(START)
  await clock.settle()
  expect(heard.told('/link/result')).toEqual([{ id: 'c2', ok: false, detail: 'no turn is running' }])
})

// 0.3.0, the radio's «type it in, I'll send it myself»: into the prompt box as a draft, never sent
const FILL = { id: 'c3', kind: 'fill', text: 'run the tests again', args: '' }

test('a text to type goes into the prompt box after what you typed there, and is not sent', async ($, on) => {
  mock.env(on, PANEL)
  const clock = mock.clock(on)
  const heard = walkie(on, [{ status: 200, body: FILL }])
  const filled: Array<{ text: string; mode: unknown }> = []
  const submitted: string[] = []
  on('prompt.read', () => ({ value: { text: 'and then', cursor: 8 } }))
  on('prompt.fill', (_, e) => {
    filled.push({ text: e.text, mode: e.mode })
    return { isFilled: true }
  })
  on('prompt.submit', (_, e) => {
    submitted.push(e.text)
    return { text: e.text }
  })
  await $.session.start(START)
  await clock.settle()
  expect(filled).toEqual([{ text: ' run the tests again', mode: 'append' }])
  expect(submitted).toEqual([])
  expect(heard.told('/link/result')).toEqual([{ id: 'c3', ok: true, detail: 'filled' }])
})

test('an empty prompt box takes the text as it is; a box that takes nothing is said so', async ($, on) => {
  mock.env(on, PANEL)
  const clock = mock.clock(on)
  const heard = walkie(on, [{ status: 200, body: FILL }, { status: 200, body: { ...FILL, id: 'c4' } }])
  const filled: Array<{ text: string; mode: unknown }> = []
  on('prompt.read', () => ({ value: { text: '', cursor: 0 } }))
  on('prompt.fill', (_, e) => {
    filled.push({ text: e.text, mode: e.mode })
    return { isFilled: filled.length === 1 } // the second: no box took it (a refusal of a hook's own is not passed on)
  })
  await $.session.start(START)
  await clock.settle()
  await clock.advance(1_000)
  await clock.settle()
  expect(filled[0]).toEqual({ text: 'run the tests again', mode: 'replace' })
  expect(heard.told('/link/result')).toEqual([{ id: 'c3', ok: true, detail: 'filled' },
    { id: 'c4', ok: false, detail: 'its prompt box did not take it' }])
})

test('the session\'s end says goodbye and stops asking', async ($, on) => {
  mock.env(on, PANEL)
  const clock = mock.clock(on)
  const heard = walkie(on, [{ status: 204 }])
  await $.session.start(START)
  await clock.settle()
  await $.session.end({ sessionId: 's1', reason: 'exit' })
  await clock.advance(60_000)
  expect(heard.paths().slice(-1)).toEqual(['/link/bye'])
})
