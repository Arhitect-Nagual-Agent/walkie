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
    done = subprocess.run([node, str(BRIDGE / "extension.test.js")], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_both_ends_sign_alike(bridge):
    expected = sign("t" * 64, "POST", "/bridge/tabs", "w1", "1700000000000", "00112233445566778899aabbccddeeff",
                    sha(bridge["body"].encode("utf-8")))
    assert bridge["signed"] == expected


def test_anything_off_the_allowlist_is_refused(bridge):
    assert bridge["refusedUnknown"] == {"ok": False, "detail": "unknown command: terminal_run"}
    assert bridge["refusedBadId"] == {"ok": False, "detail": "not a session id"}
    # only what walkie sends: no files opened, no saves, no closing — nothing a forged command could use more
    assert bridge["allowlist"] == ["claude_last", "claude_new", "claude_open", "codex_new", "codex_open", "codex_sidebar",
                                   "show"]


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
