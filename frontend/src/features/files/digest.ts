/**
 * SHA-256 of files and parts of them. Browsers only offer it on HTTPS and localhost. Without
 * it everything here returns null: uploads still work, but nobody checks what arrives.
 */
const subtle = () => globalThis.crypto?.subtle as SubtleCrypto | undefined

const SAMPLE = 1024 * 1024

const toHex = (bytes: Uint8Array) => Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')

export async function sha256(data: BufferSource): Promise<Uint8Array | null> {
  const digest = await subtle()?.digest('SHA-256', data)
  return digest ? new Uint8Array(digest) : null
}

export async function sha256Hex(data: BufferSource): Promise<string | null> {
  const digest = await sha256(data)
  return digest && toHex(digest)
}

/** Value of the Content-Digest header (RFC 9530). */
export const contentDigest = (digest: Uint8Array) => `sha-256=:${btoa(String.fromCharCode(...digest))}:`

/**
 * Recognizes a file by its size and 1 MiB from its start, middle and end. The same as
 * `fingerprint` in backend/app/services/uploads.py.
 */
export async function fingerprint(file: Blob): Promise<string | null> {
  if (!subtle()) return null
  const { size } = file
  const parts = size <= 3 * SAMPLE
    ? [file]
    : [0, Math.floor((size - SAMPLE) / 2), size - SAMPLE].map((at) => file.slice(at, at + SAMPLE))
  return sha256Hex(await new Blob([String(size), ...parts]).arrayBuffer())
}
