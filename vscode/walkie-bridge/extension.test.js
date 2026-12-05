// Runs the bridge's own logic under node with a stand-in for the `vscode` module, and prints what it computed as
// JSON for tests/test_bridge_contract.py to check against walkie's Python side: the HMAC both ends must agree on, the
// allowlist refusing anything else, the tabs described as walkie expects them, each command doing what it says.
'use strict'

const Module = require('module')
const fs = require('fs')
const os = require('os')
const path = require('path')

class TabInputWebview { constructor(viewType) { this.viewType = viewType } }
class TabInputText { constructor(fsPath) { this.uri = { fsPath } } }
const ran = []
const closed = []
const opened = []
// one column with one file tab in front, as a window might hold it
const fileTab = { label: 'app.py', isPinned: false, isActive: true, input: new TabInputText('/work/app.py') }
const column = { viewColumn: 1, isActive: true, tabs: [fileTab], activeTab: fileTab }
const fakeVscode = {
  TabInputWebview, TabInputText,
  TabInputCustom: class {}, TabInputTextDiff: class {}, TabInputNotebook: class {}, TabInputTerminal: class {},
  window: {
    tabGroups: { all: [column], activeTabGroup: { viewColumn: 4 }, close: async tab => { closed.push(tab.label); return true } },
    state: { focused: true },
    showTextDocument: async (uri, options) => { opened.push([uri.fsPath, options.preview]) },
  },
  workspace: { workspaceFolders: [{ uri: { fsPath: __dirname } }] },
  env: { sessionId: 'w-test' },
  Uri: { file: fsPath => ({ fsPath }), parse: text => ({ text }) },
  DiagnosticSeverity: { Error: 0, Warning: 1, Information: 2 },
  languages: {
    getDiagnostics: () => [
      [{ fsPath: '/work/app.py' }, [
        { severity: 0, message: "name 'x' is not defined", range: { start: { line: 4 } } },
        { severity: 1, message: 'unused import', range: { start: { line: 0 } } },
        { severity: 2, message: 'a hint, not counted', range: { start: { line: 1 } } }]],
      [{ fsPath: '/work/clean.py' }, [{ severity: 2, message: 'info only', range: { start: { line: 0 } } }]],
    ],
  },
  extensions: {
    getExtension: id => (id !== 'vscode.git' ? undefined : { isActive: true, exports: { getAPI: () => ({ repositories: [
      { rootUri: { fsPath: '/work' }, state: { HEAD: { name: 'main', ahead: 2, behind: 0 }, workingTreeChanges: [1, 2, 3],
        indexChanges: [1], untrackedChanges: [1], mergeChanges: [] } }] }) } }),
  },
  commands: {
    executeCommand: async (...args) => {
      ran.push(args)
      if (args[0] === 'workbench.action.pinEditor') fileTab.isPinned = true
      if (args[0] === 'workbench.action.unpinEditor') fileTab.isPinned = false
      return undefined
    },
  },
}
const resolve = Module._resolveFilename
Module._resolveFilename = function (request, ...rest) {
  return request === 'vscode' ? 'vscode' : resolve.call(this, request, ...rest)
}
require.cache.vscode = { id: 'vscode', filename: 'vscode', loaded: true, exports: fakeVscode }

const { _forTests } = require(path.join(__dirname, 'extension.js'))

async function commands(kind, args = {}) {
  ran.length = 0
  const result = await _forTests.run({ id: kind, kind, args })
  return { result, ran: ran.map(call => call.map(a => (a === undefined ? null : a))) }
}

async function main() {
  const token = 't'.repeat(64)
  const body = JSON.stringify({ tabs: [] })
  const signed = _forTests.sign(token, ['POST', '/bridge/tabs', 'w1', '1700000000000', '00112233445566778899aabbccddeeff',
    _forTests.sha(body)])
  const refusedUnknown = await _forTests.run({ id: 'x', kind: 'terminal_run', args: { command: 'rm -rf /' } })
  const refusedBadId = await _forTests.run({ id: 'y', kind: 'claude_open', args: { session: '../../etc/passwd' } })
  const claudeTab = _forTests.describe({ input: new TabInputWebview('mainThreadWebview-claudeVSCodePanel'), label: 'Fix bug',
    isActive: true, isPinned: false, isPreview: false, isDirty: false }, { viewColumn: 1, isActive: true }, 0, 0)
  const describedFile = _forTests.describe({ input: new TabInputText('/work/a.py'), label: 'a.py', isActive: false,
    isPinned: true, isPreview: false, isDirty: true }, { viewColumn: 2, isActive: false }, 1, 3)
  const claudeNew = (await commands('claude_new')).ran
  const codexNew = (await commands('codex_new')).ran
  // 0.3.0, batch 2 — the radio's tabs and editor
  const pin = await commands('pin', { label: 'app.py' })
  const pinnedAlready = await commands('pin', { label: 'app.py' })
  const unpin = await commands('unpin', { label: 'app.py' })
  const close = await commands('close', { label: 'app.py' })
  const closeNone = await commands('close', { label: 'nothing.py' })
  const saveAll = await commands('save_all')
  const problems = await commands('problems')
  const git = await commands('git')
  const notes = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'walkie-bridge-')), 'notes')
  fs.mkdirSync(notes)
  const note = path.join(notes, '2026-12-05 01-00-00.md')
  fs.writeFileSync(note, '# The senior\n')
  process.env.WALKIE_HOME = path.dirname(notes)
  const open = {
    inside: await commands('open_file', { path: __filename }),
    note: await commands('open_file', { path: note }),
    relative: await commands('open_file', { path: 'extension.js' }),
    missing: await commands('open_file', { path: path.join(__dirname, 'no-such-file.js') }),
    folder: await commands('open_file', { path: __dirname }),
    outside: await commands('open_file', { path: path.join(__dirname, '..', '..', 'README.md') }),
  }
  fs.rmSync(path.dirname(notes), { recursive: true, force: true })
  console.log(JSON.stringify({ body, signed, refusedUnknown, refusedBadId, claudeTab, fileTab: describedFile, claudeNew,
    codexNew, pin, pinnedAlready, unpin, close, closed, closeNone, saveAll, problems, git, open,
    opened: opened.map(([file, preview]) => [path.basename(file), preview]),
    allowlist: Object.keys(_forTests.RUN).sort() }))
}

main().catch(error => { console.error(error); process.exit(1) })
