import { afterEach, expect, it, vi } from 'vitest'
import { contentDigest, fingerprint, sha256 } from './digest'

afterEach(() => vi.unstubAllGlobals())

async function hash(...parts: BlobPart[]) {
  const digest = await crypto.subtle.digest('SHA-256', await new Blob(parts).arrayBuffer())
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')
}

it('reads small files completely', async () => {
  const data = new Uint8Array(2560).map((_, i) => i % 256)
  expect(await fingerprint(new Blob([data]))).toBe(await hash('2560', data))
})

it('reads start, middle and end of large files, as the server does', async () => {
  const MB = 1024 * 1024
  const data = new Uint8Array(5 * MB + 1).map((_, i) => (i * 7) % 251)
  const middle = Math.floor((data.length - MB) / 2)
  expect(await fingerprint(new Blob([data]))).toBe(await hash(String(data.length), data.subarray(0, MB), data.subarray(middle, middle + MB), data.subarray(data.length - MB)))
})

it('writes the header of RFC 9530', async () => {
  const digest = await sha256(new TextEncoder().encode('hello'))
  expect(contentDigest(digest!)).toBe('sha-256=:LPJNul+wow4m6DsqxbninhsWHlwfp0JecwQzYpOLmCQ=:')
})

it('works without HTTPS, only without checksums', async () => {
  vi.stubGlobal('crypto', {})
  expect(await sha256(new Uint8Array(3))).toBeNull()
  expect(await fingerprint(new Blob(['abc']))).toBeNull()
})
