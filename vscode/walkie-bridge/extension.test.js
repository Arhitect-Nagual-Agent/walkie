// Runs the bridge's own logic under node with a stand-in for the `vscode` module, and prints what it computed as
// JSON for tests/test_bridge_contract.py to check against walkie's Python side: the HMAC both ends must agree on, the
// allowlist refusing anything else, the tabs described as walkie expects them.
'use strict'

const Module = require('module')
const path = require('path')

class TabInputWebview { constructor(viewType) { this.viewType = viewType } }
class TabInputText { constructor(fsPath) { this.uri = { fsPath } } }
const ran = []
const fakeVscode = {
  TabInputWebview, TabInputText,
  TabInputCustom: class {}, TabInputTextDiff: class {}, TabInputNotebook: class {}, TabInputTerminal: class {},
  window: { tabGroups: { all: [], activeTabGroup: { viewColumn: 4 } }, state: { focused: true } },
  env: { sessionId: 'w-test' },
  commands: { executeCommand: async (...args) => { ran.push(args); return undefined } },
}
const resolve = Module._resolveFilename
Module._resolveFilename = function (request, ...rest) {
  return request === 'vscode' ? 'vscode' : resolve.call(this, request, ...rest)
}
require.cache.vscode = { id: 'vscode', filename: 'vscode', loaded: true, exports: fakeVscode }

const { _forTests } = require(path.join(__dirname, 'extension.js'))

async function main() {
  const token = 't'.repeat(64)
  const body = JSON.stringify({ tabs: [] })
  const signed = _forTests.sign(token, ['POST', '/bridge/tabs', 'w1', '1700000000000', '00112233445566778899aabbccddeeff',
    _forTests.sha(body)])
  const refusedUnknown = await _forTests.run({ id: 'x', kind: 'terminal_run', args: { command: 'rm -rf /' } })
  const refusedBadId = await _forTests.run({ id: 'y', kind: 'claude_open', args: { session: '../../etc/passwd' } })
  const claudeTab = _forTests.describe({ input: new TabInputWebview('mainThreadWebview-claudeVSCodePanel'), label: 'Fix bug',
    isActive: true, isPinned: false, isPreview: false, isDirty: false }, { viewColumn: 1, isActive: true }, 0, 0)
  const fileTab = _forTests.describe({ input: new TabInputText('/work/a.py'), label: 'a.py', isActive: false,
    isPinned: true, isPreview: false, isDirty: true }, { viewColumn: 2, isActive: false }, 1, 3)
  ran.length = 0
  await _forTests.run({ id: 'z', kind: 'claude_new', args: {} })
  const claudeNew = ran.map((args) => args.map((a) => (a === undefined ? null : a)))
  ran.length = 0
  await _forTests.run({ id: 'n', kind: 'codex_new', args: {} })
  const codexNew = ran.map((args) => args.map((a) => (a === undefined ? null : a)))
  console.log(JSON.stringify({ body, signed, refusedUnknown, refusedBadId, claudeTab, fileTab, claudeNew, codexNew,
    allowlist: Object.keys(_forTests.RUN).sort() }))
}

main().catch(error => { console.error(error); process.exit(1) })
