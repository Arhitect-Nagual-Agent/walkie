// The VS Code end of walkie's bridge (walkie/link.py is walkie's end).
//
// walkie hears you; this sees and moves the editor: it tells walkie the tabs of every column as they are (name, kind,
// pinned, active), shows a tab, reopens a closed Claude Code session by its id, opens a new one, opens a Codex thread by
// its id or Codex's side bar, a new Codex thread; closes, pins or unpins the tab you named, opens a file walkie found,
// saves all, reads Problems and git (0.3.0) — all through VS Code's own API, no key pressed. Only what walkie uses is here.
//
// Only an allowlist: every command is one of RUN's, its arguments checked here — no command by name, no terminal, no
// text typed anywhere, a file opened only inside this window's folders or walkie's notes. The bridge opens no port of
// its own: it asks walkie's (127.0.0.1) «anything for me?», and
// walkie holds the question until it has a command (a long poll). Each request carries an HMAC of itself under the
// token in ~/.walkie/link.token (the token itself never goes on the wire), and each answer must carry walkie's own
// HMAC of it: a program that took the port while walkie was down learns nothing and is not obeyed.
'use strict'

const vscode = require('vscode')
const http = require('http')
const crypto = require('crypto')
const fs = require('fs')
const os = require('os')
const path = require('path')

const PORT = 47614
const WAIT_S = 25 // walkie answers a question when it has a command, or after this
const RETRY_MS = 15000 // walkie is off, refuses, or someone else is on its port: ask again this often
const TABS_MS = 400 // the tabs are told this long after their last change
const SHOWN_MS = 2500 // a tab asked for must be the active one of its column within this
const LAST_MS = 400
const COMMAND_MS = 6000 // a command VS Code holds (a dialog nobody answers) is answered at this limit —
// before walkie (8 s) stops waiting, so the reason reaches it
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const GROUPS = ['First', 'Second', 'Third', 'Fourth', 'Fifth', 'Sixth', 'Seventh', 'Eighth']
const CLAUDE = /claudeVSCodePanel/i
const CODEX = /chatgpt|codex/i
const MESSAGE_CHARS = 200

const state = { on: false, hello: false, window: '', token: undefined, timer: undefined }

function activate(context) {
  state.on = true
  state.window = vscode.env.sessionId
  const later = () => {
    clearTimeout(state.timer)
    state.timer = setTimeout(() => void tell().catch(() => undefined), TABS_MS)
  }
  context.subscriptions.push(
    vscode.window.tabGroups.onDidChangeTabs(later),
    vscode.window.tabGroups.onDidChangeTabGroups(later),
    vscode.window.onDidChangeWindowState(later),
    { dispose: () => { state.on = false; clearTimeout(state.timer) } },
  )
  void loop().catch(() => undefined)
}

function deactivate() {
  const was = state.on
  state.on = false
  return was && state.hello ? call('POST', '/bridge/bye', {}).catch(() => undefined) : undefined
}

async function loop() {
  while (state.on) {
    try {
      if (!state.hello) {
        const said = await call('POST', '/bridge/hello', about())
        if (said.status !== 200) {
          await sleep(RETRY_MS)
          continue
        }
        state.hello = true
        await tell()
      }
      const asked = await call('GET', `/bridge/next?wait=${WAIT_S}`, undefined, WAIT_S)
      if (asked.status === 409) {
        state.hello = false // walkie was started anew: hello again
      } else if (asked.status === 200 && asked.json && typeof asked.json.id === 'string') {
        const done = await run(asked.json)
        await call('POST', '/bridge/result', { id: asked.json.id, ...done })
      } else if (asked.status !== 204) {
        state.hello = false
        await sleep(RETRY_MS)
      }
    } catch {
      await sleep(RETRY_MS)
    }
  }
}

function about() {
  return {
    window: state.window,
    folders: (vscode.workspace.workspaceFolders || []).map(f => f.uri.fsPath),
    focused: vscode.window.state.focused,
    version: vscode.version,
  }
}

async function tell() {
  if (!state.hello) return
  await call('POST', '/bridge/tabs', { tabs: tabs(), focused: vscode.window.state.focused })
}

function tabs() {
  const out = []
  vscode.window.tabGroups.all.forEach((group, number) =>
    group.tabs.forEach((tab, index) => out.push(describe(tab, group, number, index))),
  )
  return out
}

function describe(tab, group, number, index) {
  const input = tab.input
  let kind = 'other'
  let file
  if (input instanceof vscode.TabInputWebview) kind = CLAUDE.test(input.viewType) ? 'claude' : CODEX.test(input.viewType) ? 'codex' : 'webview'
  else if (input instanceof vscode.TabInputCustom) kind = CODEX.test(input.viewType) ? 'codex' : 'custom'
  else if (input instanceof vscode.TabInputText) [kind, file] = ['file', input.uri.fsPath]
  else if (input instanceof vscode.TabInputTextDiff) [kind, file] = ['diff', input.modified.fsPath]
  else if (input instanceof vscode.TabInputNotebook) [kind, file] = ['notebook', input.uri.fsPath]
  else if (input instanceof vscode.TabInputTerminal) kind = 'terminal'
  return {
    group: number, column: group.viewColumn, index, label: tab.label, kind,
    active: tab.isActive, groupActive: group.isActive, pinned: tab.isPinned, preview: tab.isPreview, dirty: tab.isDirty,
    ...(file ? { file } : {}),
  }
}

// --- the allowlist ---------------------------------------------------------------------------------------------

const RUN = {
  show: async args => {
    await show(named(args))
    return done()
  },
  claude_open: async args => {
    const session = String(args.session || '')
    if (!UUID.test(session)) return refused('not a session id')
    const column = Number.isInteger(args.column) && args.column >= 1 && args.column <= 9 ? args.column : undefined
    await vscode.commands.executeCommand('claude-vscode.editor.open', session, undefined, column)
    return done()
  },
  claude_new: async () => { // in the editor group in front of you, not wherever Claude Code's own tabs happen to be
    await vscode.commands.executeCommand('claude-vscode.editor.open', undefined, undefined,
      vscode.window.tabGroups.activeTabGroup?.viewColumn)
    return done()
  },
  claude_last: async () => { // the chat in front scrolled to its last message, the prompt box given the keys back
    await vscode.commands.executeCommand('claude-vscode.focusLastMessage')
    await sleep(LAST_MS)
    await vscode.commands.executeCommand('claude-vscode.focus')
    return done()
  },
  codex_open: async args => {
    const thread = String(args.thread || '')
    if (!UUID.test(thread)) return refused('not a Codex thread id')
    const opened = await vscode.env.openExternal(vscode.Uri.parse(`vscode://openai.chatgpt/local/${thread}`))
    return opened ? done() : refused('Codex did not open the thread')
  },
  codex_sidebar: async () => { // Codex's side bar shown, its chat box given the keyboard
    await vscode.commands.executeCommand('chatgpt.openSidebar')
    return done()
  },
  codex_new: async () => { // a new thread in Codex (0.3.0, the radio's codex_new): Codex's own command
    await vscode.commands.executeCommand('chatgpt.newChat')
    return done()
  },
  // 0.3.0, batch 2 — the radio's tabs and editor
  close: async args => { // the tab you named, only when you asked to close it (walkie decides that)
    const found = named(args)
    const closed = await vscode.window.tabGroups.close(found.tab, true)
    return closed ? done() : refused('the tab did not close — VS Code may be asking you something')
  },
  pin: async args => pin(named(args), true),
  unpin: async args => pin(named(args), false),
  open_file: async args => { // a file walkie found in a session's folder, or the senior's note — kept open, no preview
    const file = String(args.path || '')
    if (!path.isAbsolute(file)) return refused('not a full path')
    let real
    try {
      real = fs.realpathSync(file)
    } catch {
      return refused('no such file')
    }
    if (!fs.statSync(real).isFile()) return refused('not a file')
    const roots = [...(vscode.workspace.workspaceFolders || []).map(f => f.uri.fsPath), path.join(home(), 'notes')]
    if (!roots.some(root => inside(real, root))) return refused("outside this window's folders")
    await vscode.window.showTextDocument(vscode.Uri.file(real), { preview: false })
    return done()
  },
  problems: async () => { // errors and warnings in Problems, the worst files first
    let errors = 0
    let warnings = 0
    const files = []
    for (const [uri, list] of vscode.languages.getDiagnostics()) {
      const bad = list.filter(d => d.severity === vscode.DiagnosticSeverity.Error)
      const weak = list.filter(d => d.severity === vscode.DiagnosticSeverity.Warning)
      if (!bad.length && !weak.length) continue
      errors += bad.length
      warnings += weak.length
      const first = bad[0] || weak[0]
      files.push({ file: uri.fsPath, errors: bad.length, warnings: weak.length, line: first.range.start.line + 1,
        first: String(first.message).slice(0, MESSAGE_CHARS) })
    }
    files.sort((a, b) => b.errors - a.errors || b.warnings - a.warnings)
    return { ok: true, detail: '', data: { errors, warnings, files: files.slice(0, 12) } }
  },
  git: async () => { // each repository of the window: branch, what is not committed, ahead and behind
    const extension = vscode.extensions.getExtension('vscode.git')
    if (!extension) return refused('git is off in VS Code')
    const api = (extension.isActive ? extension.exports : await extension.activate()).getAPI(1)
    const repositories = api.repositories.map(repository => {
      const head = repository.state.HEAD || {}
      return { root: repository.rootUri.fsPath, branch: head.name || '', ahead: head.ahead || 0, behind: head.behind || 0,
        changed: repository.state.workingTreeChanges.length, staged: repository.state.indexChanges.length,
        untracked: (repository.state.untrackedChanges || []).length, merging: repository.state.mergeChanges.length }
    })
    return { ok: true, detail: '', data: repositories }
  },
  save_all: async () => {
    await vscode.commands.executeCommand('workbench.action.files.saveAll')
    return done()
  },
}

async function run(command) {
  const handler = Object.prototype.hasOwnProperty.call(RUN, command.kind) ? RUN[command.kind] : undefined
  if (!handler) return refused(`unknown command: ${String(command.kind).slice(0, 40)}`)
  const args = typeof command.args === 'object' && command.args !== null ? command.args : {}
  const work = Promise.resolve()
    .then(() => handler(args))
    .catch(error => refused(error instanceof Error ? error.message : String(error)))
  const limit = new Promise(resolve => {
    const timer = setTimeout(() => resolve(refused(`VS Code did not answer in ${Math.round(COMMAND_MS / 1000)} s — `
      + 'it may be waiting for you in a dialog')), COMMAND_MS)
    work.finally(() => clearTimeout(timer))
  })
  return Promise.race([work, limit])
}

/** The one open tab walkie named: by its label (and its column, when two columns have one so named). */
function named(args) {
  const label = String(args.label || '')
  const found = []
  vscode.window.tabGroups.all.forEach((group, number) =>
    group.tabs.forEach((tab, index) => {
      if (tab.label === label && (args.column === undefined || group.viewColumn === args.column)) {
        found.push({ tab, group, number, index, label })
      }
    }),
  )
  if (found.length === 0) throw new Error(`no open tab named «${label}»`)
  if (found.length > 1) throw new Error(`two tabs are named «${label}» — I can't tell them apart`)
  return found[0]
}

/** The tab in front of its column, and that column given the keys — VS Code's own commands, no key pressed. */
async function show(found) {
  const column = found.group.viewColumn
  if (!(column >= 1 && column <= GROUPS.length)) throw new Error('that column is out of reach')
  await vscode.commands.executeCommand(`workbench.action.focus${GROUPS[column - 1]}EditorGroup`)
  await vscode.commands.executeCommand('workbench.action.openEditorAtIndex', found.index)
  if (await shown(found, 700)) return
  if (found.index < 9) { // the numbered command, as Alt+1…9 run it, when the one with a number given did nothing
    await vscode.commands.executeCommand(`workbench.action.openEditorAtIndex${found.index + 1}`)
    if (await shown(found, SHOWN_MS)) return
  }
  throw new Error(`the tab «${found.label}» did not come up`)
}

async function shown(found, ms) {
  const end = Date.now() + ms
  while (Date.now() < end) {
    const group = vscode.window.tabGroups.all.find(g => g.viewColumn === found.group.viewColumn)
    if (group && group.isActive && group.activeTab && group.activeTab.label === found.label) return true
    await sleep(100)
  }
  return false
}

/** Pins or unpins the tab: brought up first (VS Code pins the editor in front), then checked. */
async function pin(found, pinned) {
  if (found.tab.isPinned === pinned) return done(pinned ? 'already pinned' : 'not pinned')
  await show(found)
  await vscode.commands.executeCommand(pinned ? 'workbench.action.pinEditor' : 'workbench.action.unpinEditor')
  const again = named({ label: found.label, column: found.group.viewColumn })
  return again.tab.isPinned === pinned ? done() : refused(pinned ? 'the tab did not pin' : 'the tab did not unpin')
}

/** Whether ``file`` (a real path) lies inside ``root``, links resolved. */
function inside(file, root) {
  let real
  try {
    real = fs.realpathSync(root)
  } catch {
    return false
  }
  const relative = path.relative(real, file)
  return relative !== '' && !relative.startsWith('..') && !path.isAbsolute(relative)
}

function done(detail = '') {
  return { ok: true, detail }
}

function refused(detail) {
  return { ok: false, detail }
}

// --- the wire --------------------------------------------------------------------------------------------------

function home() {
  return process.env.WALKIE_HOME || path.join(os.homedir(), '.walkie')
}

function port() {
  try {
    const written = Number(fs.readFileSync(path.join(home(), 'link.port'), 'utf8').trim())
    if (Number.isInteger(written) && written > 0) return written
  } catch {
    // no file yet: walkie has not run since setup
  }
  const told = Number(process.env.WALKIE_PORT)
  return Number.isInteger(told) && told > 0 ? told : PORT
}

function readToken() {
  try {
    return fs.readFileSync(path.join(home(), 'link.token'), 'utf8').trim() || undefined
  } catch {
    return undefined
  }
}

function sign(token, parts) {
  return crypto.createHmac('sha256', token).update(parts.join('\n')).digest('hex')
}

function sha(text) {
  return crypto.createHash('sha256').update(text || '', 'utf8').digest('hex')
}

/** One request to walkie: resolves {status, json}; 0 — no answer, -1 — an answer not signed by walkie. Never rejects. */
function call(method, route, body, waitS = 0) {
  state.token = state.token || readToken()
  const token = state.token
  if (!token) return Promise.resolve({ status: 0 })
  const raw = body === undefined ? '' : JSON.stringify(body)
  const ts = String(Date.now())
  const nonce = crypto.randomBytes(16).toString('hex')
  const headers = {
    'x-walkie-window': state.window,
    'x-walkie-ts': ts,
    'x-walkie-nonce': nonce,
    authorization: `Walkie ${sign(token, [method, route, state.window, ts, nonce, sha(raw)])}`,
    'content-type': 'application/json; charset=utf-8',
    'content-length': Buffer.byteLength(raw),
  }
  return new Promise(resolve => {
    const request = http.request(
      { host: '127.0.0.1', port: port(), method, path: route, headers, timeout: (waitS + 10) * 1000 },
      response => {
        const chunks = []
        response.on('data', chunk => chunks.push(chunk))
        response.on('end', () => {
          const text = Buffer.concat(chunks).toString('utf8')
          if (response.headers['x-walkie-proof'] !== sign(token, ['walkie', nonce, String(response.statusCode), sha(text)])) {
            state.token = undefined // read again next time: walkie may keep another token now
            resolve({ status: -1 })
            return
          }
          let json
          try {
            json = text ? JSON.parse(text) : undefined
          } catch {
            json = undefined
          }
          resolve({ status: response.statusCode || 0, json })
        })
        response.on('error', () => resolve({ status: 0 }))
      },
    )
    request.on('timeout', () => request.destroy())
    request.on('error', () => resolve({ status: 0 }))
    request.end(raw)
  })
}

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

module.exports = { activate, deactivate, _forTests: { run, describe, sign, sha, RUN } }
