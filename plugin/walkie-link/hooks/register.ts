// The session's end of the link to walkie (walkie/link.py is walkie's end).
//
// Nothing outside can reach into a Claude Code session, so the session asks walkie «anything for me?» and is answered
// at once: nothing, or one command for exactly this session — a task (put in as your own prompt), a stop of the turn
// under way, or a slash command. What came of it goes back as a result. walkie is also told when a turn starts and
// ends, when a tool waits for your permission, and when a queued task was dropped.
//
// Every request is signed (HMAC-SHA256 under the token in ~/.walkie/link.token: method, path, session, time, nonce,
// sha256 of the body) and every answer is taken only with walkie's own signature on it. The token never goes on the
// wire: a program that sits on the port learns nothing and is not obeyed.
//
// The question is never held open (no long poll), and that is the point: while a request of the plugin's is in
// flight, Claude Code waits for it at a turn's end and at the session's end — a prompt typed behind a running turn
// began up to 20 s late. A sleep holds nothing. So: a short question, then a sleep, as long as walkie says (often
// while you talk to it, rarely otherwise: each question costs the session a little processor time).
//
// A run with no person at it (`claude -p`, the SDK — walkie's own senior is one) stays off the link; WALKIE_LINK=1 or
// 0 says otherwise.
import type { EngineInterface, Register } from 'claude-code'
import { nonce, sha, sign } from './sign.mjs'

const PORT = 47614
const POLL_MS = 1_000
const MIN_POLL_MS = 250
const MAX_POLL_MS = 60_000
const RETRY_MS = 15_000 // walkie is off, refuses, or someone else is on its port: ask again this often
const SETTLE_MS = 2_000 // a task not started in this time waits for the turn under way
const ACTION_CHARS = 120
const PANEL = 'claude-vscode'
const GOES_ON = ['clear', 'resume'] // the process lives on under a new session id

type Command = { id: string; kind: string; text: string; args: string }
type Reply = { status: number; text: string; again?: number }
type Told = Record<string, unknown>
type Link = { on: boolean; polling: boolean; base: string; token?: string; running?: string }

export const register: Register = on => {
  const link: Link = { on: false, polling: false, base: `http://127.0.0.1:${PORT}` }

  on('session.start', async ($, e, next) => {
    const started = await next(e)
    if (await wanted($, e.isInteractive)) {
      link.on = true
      if (!link.polling) { // one loop a process, however many times a session starts in it
        link.polling = true
        void poll($, link).catch(() => undefined).finally(() => { link.polling = false })
      }
    }
    return started
  })

  on('session.end', async ($, e, next) => {
    if (link.on) {
      if (!GOES_ON.includes(e.reason)) link.on = false
      await call($, link, '/link/bye', {}, e.sessionId)
    }
    return next(e)
  })

  on('turn.start', ($, e, next) => {
    if (e.agentId === undefined) {
      link.running = e.turnId
      if (link.on) void call($, link, '/link/event', { kind: 'turn_start', turnId: e.turnId })
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const completed = await next(e)
    if (e.agentId === undefined) {
      if (link.running === e.turnId) link.running = undefined
      if (link.on) {
        void call($, link, '/link/event', { kind: 'turn_complete', turnId: e.turnId, isAborted: e.isAborted,
          durationMs: e.durationMs })
      }
    }
    return completed
  })

  on('classic.PermissionRequest', async ($, e, next) => {
    const decided = await next(e)
    if (link.on && decided.decision === undefined) {
      void call($, link, '/link/event', { kind: 'waiting', action: `${e.tool_name} ${target(e.tool_input)}`.trim() })
    }
    return decided
  }).catch(($, e, next) => next(e)) // the plugin only listens here: its failure must never decide a permission
}

/** A tab of the VS Code panel or a person's terminal links; a run with no person at it does not, unless told to. */
async function wanted($: EngineInterface, isInteractive: boolean): Promise<boolean> {
  const told = await $.env.get('WALKIE_LINK')
  if (told === '0') return false
  return told === '1' || isInteractive || (await $.env.get('CLAUDE_CODE_ENTRYPOINT')) === PANEL
}

async function poll($: EngineInterface, link: Link): Promise<void> {
  link.base = await base($)
  while (link.on) {
    const { status, text, again } = await call($, link, '/link/next')
    if (!link.on) break
    if (status === 409 && (await hello($, link))) continue
    if (status === 200) {
      let command: Command | undefined
      try {
        command = JSON.parse(text) as Command
      } catch {
        command = undefined // a garbled answer is no command, and the loop goes on
      }
      if (command !== undefined) await run($, link, command)
    }
    if (status !== 200 && status !== 204) link.base = await base($) // walkie may have come back on another port
    await $.clock.sleep(status === 200 || status === 204 ? (again ?? POLL_MS) : RETRY_MS)
  }
}

/** walkie does not know this session yet (its first question, or walkie was started anew). */
async function hello($: EngineInterface, link: Link): Promise<boolean> {
  const about = { cwd: await $.session.cwd(), running: link.running ?? null }
  return (await call($, link, '/link/hello', about)).status === 200
}

async function run($: EngineInterface, link: Link, command: Command): Promise<void> {
  const done = (ok: boolean, detail: string) => call($, link, '/link/result', { id: command.id, ok, detail })
  if (command.kind === 'abort') {
    if (link.running === undefined) {
      await done(false, 'no turn is running')
      return
    }
    const failed = await $.turn.abort({ turnId: link.running }).then(() => '', why)
    await done(failed === '', failed)
  } else if (command.kind === 'task' || command.kind === 'command') {
    // A task settles when its turn starts, a command when it is done; both wait for the session to be idle. Never
    // waited for longer than SETTLE_MS, or a stop could not reach the turn they wait behind: then the answer says
    // «queued» (behind the turn under way) or «starting», and walkie hears later whether it started or was dropped.
    const behind = link.running !== undefined
    const work =
      command.kind === 'task'
        ? $.prompt.submit({ text: command.text, asUser: true }).then(entered => entered.drop ?? '')
        : $.command.run({ command: command.text, args: command.args }).then(() => '')
    const outcome = work.catch(why)
    const late = $.clock.sleep(SETTLE_MS).then(() => undefined, () => undefined)
    const settled = await Promise.race([outcome, late])
    if (settled === undefined) {
      await done(true, behind ? 'queued' : 'starting')
      void outcome.then(reason =>
        call($, link, '/link/event', { kind: reason === '' ? 'started' : 'dropped', id: command.id, reason }),
      )
    } else {
      await done(settled === '', settled === '' ? 'started' : settled)
    }
  } else if (command.kind === 'fill') {
    // «type it in, I'll send it myself» (0.3.0, the radio's type): into the prompt box as a draft — never sent. What
    // you had typed there stays, before it.
    const box = await $.prompt.read().catch(() => ({ text: '', cursor: 0 }))
    const draft = box.text.trim() !== ''
    const text = draft && !/\s$/.test(box.text) ? ` ${command.text}` : command.text
    const put = await $.prompt.fill({ text, mode: draft ? 'append' : 'replace' }).then(
      filled => (filled.isFilled ? '' : filled.refusal || 'its prompt box did not take it'),
      why,
    )
    await done(put === '', put === '' ? 'filled' : put)
  } else {
    await done(false, `unknown command: ${command.kind}`)
  }
}

/** One signed call to walkie: a POST with a body, else a GET. Never rejects; status 0 — no answer, -1 — an answer
 * without walkie's signature (someone else on the port): nothing of it is taken. */
async function call($: EngineInterface, link: Link, path: string, body?: Told, session?: string): Promise<Reply> {
  try {
    link.token ??= await token($)
    if (link.token === undefined) return { status: 0, text: '' }
    const method = body === undefined ? 'GET' : 'POST'
    const raw = body === undefined ? '' : JSON.stringify(body)
    const who = session ?? (await $.session.id())
    const ts = String(Date.now())
    const once = nonce()
    const headers = {
      authorization: `Walkie ${await sign(link.token, [method, path, who, ts, once, await sha(raw)])}`,
      'content-type': 'application/json',
      'x-walkie-session': who,
      'x-walkie-ts': ts,
      'x-walkie-nonce': once,
    }
    const init = body === undefined ? { headers } : { method: 'POST', headers, body: raw }
    const reply = await $.http.fetch(`${link.base}${path}`, init)
    const proof = await sign(link.token, ['walkie', once, String(reply.status), await sha(reply.text)])
    if (reply.headers['x-walkie-proof'] !== proof) {
      link.token = undefined // read it again next time: walkie may keep another token now
      return { status: -1, text: '' }
    }
    const again = Number(reply.headers['x-walkie-again-ms'])
    const paced = Number.isFinite(again) && again >= MIN_POLL_MS && again <= MAX_POLL_MS
    return { status: reply.status, text: reply.text, again: paced ? again : undefined }
  } catch {
    return { status: 0, text: '' }
  }
}

/** walkie's folder: WALKIE_HOME, else ~/.walkie (USERPROFILE first: on Windows, Git and Emacs set a HOME of their own). */
async function home($: EngineInterface): Promise<string> {
  return (await $.env.get('WALKIE_HOME')) || `${(await $.env.get('USERPROFILE')) || (await $.env.get('HOME'))}/.walkie`
}

/** The token walkie wrote into its folder; none while walkie has never run on this computer. */
async function token($: EngineInterface): Promise<string | undefined> {
  const read = await $.fs.read(`${await home($)}/link.token`).catch(() => '')
  return read.trim() || undefined
}

/** Where walkie listens: the port it wrote down when it started, else WALKIE_PORT, else the default. */
async function base($: EngineInterface): Promise<string> {
  const written = Number((await $.fs.read(`${await home($)}/link.port`).catch(() => '')).trim())
  const told = Number(await $.env.get('WALKIE_PORT'))
  const port = Number.isInteger(written) && written > 0 ? written : Number.isInteger(told) && told > 0 ? told : PORT
  return `http://127.0.0.1:${port}`
}

function why(error: unknown): string {
  const said = error instanceof Error ? error.message : String(error)
  return said || 'failed'
}

function target(input: unknown): string {
  if (typeof input !== 'object' || input === null) return ''
  const fields = input as Record<string, unknown>
  const named = fields.file_path ?? fields.path ?? fields.pattern ?? fields.command
  return typeof named === 'string' ? named.slice(0, ACTION_CHARS) : ''
}
