"""The VS Code bridge (JavaScript) and walkie (Python) must sign alike, byte for byte, or every request is refused
in silence. This runs the bridge's own code under node and checks it against walkie's side."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from walkie.link import sha, sign

BRIDGE = Path(__file__).resolve().parent.parent / "vscode" / "walkie-bridge"


@pytest.fixture(scope="module")
def bridge() -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    done = subprocess.run([node, str(BRIDGE / "extension.test.js")], capture_output=True, text=True, timeout=60,
                          encoding="utf-8")  # node writes UTF-8; Windows would read «» in its own code page
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_both_ends_sign_alike(bridge):
    expected = sign("t" * 64, "POST", "/bridge/tabs", "w1", "1700000000000", "00112233445566778899aabbccddeeff",
                    sha(bridge["body"].encode("utf-8")))
    assert bridge["signed"] == expected


def test_anything_off_the_allowlist_is_refused(bridge):
    assert bridge["refusedUnknown"] == {"ok": False, "detail": "unknown command: terminal_run"}
    assert bridge["refusedBadId"] == {"ok": False, "detail": "not a session id"}
    # only what walkie sends — no terminal, no command by name, nothing typed; a file only inside the window's folders
    assert bridge["allowlist"] == ["claude_last", "claude_new", "claude_open", "close", "codex_new", "codex_open",
                                   "codex_sidebar", "git", "open_file", "pin", "problems", "save_all", "show", "unpin"]


def test_a_tab_is_pinned_unpinned_and_closed_by_its_name(bridge):
    # 0.3.0, the radio's pin, unpin and close: the tab you named, brought up, VS Code's own command — no key pressed
    assert bridge["pin"]["result"] == {"ok": True, "detail": ""}
    assert bridge["pin"]["ran"][-1] == ["workbench.action.pinEditor"]
    assert bridge["pinnedAlready"] == {"result": {"ok": True, "detail": "already pinned"}, "ran": []}
    assert bridge["unpin"]["result"]["ok"] and bridge["unpin"]["ran"][-1] == ["workbench.action.unpinEditor"]
    assert bridge["close"]["result"] == {"ok": True, "detail": ""} and bridge["closed"] == ["app.py"]
    assert bridge["closeNone"]["result"] == {"ok": False, "detail": "no open tab named «nothing.py»"}


def test_save_all_is_vscodes_own_command(bridge):
    assert bridge["saveAll"] == {"result": {"ok": True, "detail": ""}, "ran": [["workbench.action.files.saveAll"]]}


def test_problems_and_git_come_back_as_data(bridge):
    # 0.3.0, the radio's vscode_problems and vscode_git: errors and warnings only (hints are not counted)
    assert bridge["problems"]["result"] == {"ok": True, "detail": "", "data": {"errors": 1, "warnings": 1, "files": [
        {"file": "/work/app.py", "errors": 1, "warnings": 1, "line": 5, "first": "name 'x' is not defined"}]}}
    assert bridge["git"]["result"]["data"] == [{"root": "/work", "branch": "main", "ahead": 2, "behind": 0,
                                                "changed": 3, "staged": 1, "untracked": 1, "merging": 0}]


def test_a_file_opens_only_by_a_full_path_inside_the_windows_folders_or_walkies_notes(bridge):
    opened = bridge["open"]
    assert opened["inside"]["result"] == {"ok": True, "detail": ""} and opened["note"]["result"]["ok"]
    assert bridge["opened"] == [["extension.test.js", False], ["2026-12-05 01-00-00.md", False]]  # kept, not a preview
    assert opened["relative"]["result"] == {"ok": False, "detail": "not a full path"}
    assert opened["missing"]["result"] == {"ok": False, "detail": "no such file"}
    assert opened["folder"]["result"] == {"ok": False, "detail": "not a file"}
    assert opened["outside"]["result"] == {"ok": False, "detail": "outside this window's folders"}


def test_a_new_codex_session_is_codexs_own_new_chat(bridge):
    # 0.3.0, the radio's codex_new: Codex's own command, nothing typed by the bridge
    assert bridge["codexNew"] == [["chatgpt.newChat"]]


def test_a_new_session_opens_where_you_are(bridge):
    # the video's VS Code run, 28.11: with four editor groups, «start a new session» put the tab into the first group,
    # not the one in front of you
    assert bridge["claudeNew"] == [["claude-vscode.editor.open", None, None, 4]]


def test_tabs_are_described_as_walkie_reads_them(bridge):
    assert bridge["claudeTab"]["kind"] == "claude" and bridge["claudeTab"]["column"] == 1
    assert bridge["fileTab"] == {"group": 1, "column": 2, "index": 3, "label": "a.py", "kind": "file", "active": False,
                                 "groupActive": False, "pinned": True, "preview": False, "dirty": True,
                                 "file": "/work/a.py"}
