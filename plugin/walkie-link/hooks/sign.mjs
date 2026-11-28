// HMAC-SHA256 (RFC 2104) built from SHA-256 alone: a Claude Code hooks module has crypto.subtle.digest, not HMAC.
// The plugin signs every request with it and checks walkie's proof on every answer, exactly as walkie/link.py's
// sign() does — tests/test_plugin_contract.py runs this file under node and compares, byte for byte.
const encoder = new TextEncoder()
const BLOCK = 64

/** The sha256 of a text, lowercase hex. */
export async function sha(text) {
  return hex(await crypto.subtle.digest('SHA-256', encoder.encode(text)))
}

/** HMAC-SHA256 under the token of the parts joined by line breaks, lowercase hex. */
export async function sign(token, parts) {
  let key = encoder.encode(token)
  if (key.length > BLOCK) key = new Uint8Array(await crypto.subtle.digest('SHA-256', key))
  const inner = new Uint8Array(BLOCK)
  const outer = new Uint8Array(BLOCK)
  for (let i = 0; i < BLOCK; i++) {
    const byte = i < key.length ? key[i] : 0
    inner[i] = byte ^ 0x36
    outer[i] = byte ^ 0x5c
  }
  const innerHash = new Uint8Array(await crypto.subtle.digest('SHA-256', join(inner, encoder.encode(parts.join('\n')))))
  return hex(await crypto.subtle.digest('SHA-256', join(outer, innerHash)))
}

/** 16 random bytes as 32 hex characters: a request's nonce. */
export function nonce() {
  const bytes = new Uint8Array(16)
  crypto.getRandomValues(bytes)
  return hex(bytes.buffer)
}

function join(a, b) {
  const out = new Uint8Array(a.length + b.length)
  out.set(a)
  out.set(b, a.length)
  return out
}

function hex(buffer) {
  return [...new Uint8Array(buffer)].map(b => b.toString(16).padStart(2, '0')).join('')
}
