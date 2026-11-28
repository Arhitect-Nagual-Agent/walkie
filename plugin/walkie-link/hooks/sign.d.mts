/** The sha256 of a text, lowercase hex. */
export function sha(text: string): Promise<string>
/** HMAC-SHA256 under the token of the parts joined by line breaks, lowercase hex. */
export function sign(token: string, parts: string[]): Promise<string>
/** 16 random bytes as 32 hex characters. */
export function nonce(): string
