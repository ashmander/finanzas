/**
 * Operation reference shown in error messages (spec 003 research.md R1): 8 Crockford base32
 * characters, e.g. "7K3F-9QXA". The browser generates it and sends it as X-Request-ID, so the
 * same code appears in the server logs and traces, and even a request that never reached the
 * server has one to report.
 */
const CROCKFORD = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'

type FillRandom = (bytes: Uint8Array<ArrayBuffer>) => Uint8Array

const cryptoFill: FillRandom = (bytes) => crypto.getRandomValues(bytes)

export function newReference(fill: FillRandom = cryptoFill): string {
  const bytes = fill(new Uint8Array(5))
  // 40 bits → 8 groups of 5 bits, most significant first.
  let value = 0n
  for (const byte of bytes) value = (value << 8n) | BigInt(byte)
  let chars = ''
  for (let shift = 35n; shift >= 0n; shift -= 5n) {
    chars += CROCKFORD.charAt(Number((value >> shift) & 31n))
  }
  return `${chars.slice(0, 4)}-${chars.slice(4)}`
}
