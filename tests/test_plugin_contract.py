"""The Claude Code plugin (JavaScript, HMAC built from SHA-256) and walkie (Python) must sign alike, byte for byte,
or the plugin never gets on the link — and an answer without walkie's signature must never be taken. This runs the
plugin's own signing module under node and checks it against walkie's side."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from walkie.link import sha, sign

SIGN = Path(__file__).resolve().parent.parent / "plugin" / "walkie-link" / "hooks" / "sign.mjs"
SCRIPT = """
import { sign, sha, nonce } from %s;
const out = {
  short: await sign('t'.repeat(64), ['GET', '/link/next', 's1', '1700000000000', '00112233445566778899aabbccddeeff', await sha('')]),
  long: await sign('k'.repeat(100), ['walkie', 'n', '200', await sha('{"ok":true}')]),
  unicode: await sign('t'.repeat(64), ['POST', '/link/hello', 'сессия', await sha('{"cwd":"C:/Проекты"}')]),
  shaEmpty: await sha(''),
  nonce: nonce(),
};
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def plugin() -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    script = SCRIPT % json.dumps(SIGN.as_uri())
    done = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True,
                          encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_plugin_signs_as_walkie_checks(plugin):
    assert plugin["short"] == sign("t" * 64, "GET", "/link/next", "s1", "1700000000000",
                                   "00112233445566778899aabbccddeeff", sha(b""))


def test_a_key_longer_than_a_block_and_unicode_sign_alike(plugin):
    assert plugin["long"] == sign("k" * 100, "walkie", "n", "200", sha(b'{"ok":true}'))
    assert plugin["unicode"] == sign("t" * 64, "POST", "/link/hello", "сессия", sha('{"cwd":"C:/Проекты"}'.encode()))
    assert plugin["shaEmpty"] == sha(b"")


def test_a_nonce_is_what_walkie_accepts(plugin):
    assert len(plugin["nonce"]) == 32 and all(c in "0123456789abcdef" for c in plugin["nonce"])
