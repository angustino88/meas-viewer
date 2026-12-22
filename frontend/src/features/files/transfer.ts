import { ApiError, api, putBytes } from '../../api/client'
import type { Measurement, UploadState } from '../../api/types'
import { contentDigest, sha256, sha256Hex } from './digest'

/**
 * Sends one file. It gives up only when the server refuses it or the user stops it: without
 * a connection it waits, for hours if needed, and then goes on with the chunk it was at.
 */
const PARALLEL = 2 // for each file. Browsers open at most 6 connections to one HTTP/1.1 server
const MOST_DAMAGED = 5 // times the same chunk may arrive with a wrong checksum
const LONGEST_WAIT = 30_000 // ms

export interface Listener {
  signal: AbortSignal
  onSent: (bytes: number) => void // confirmed and on their way
  onChecking: (checking: boolean) => void // reading what an earlier upload has already sent
  onWaiting: (waiting: boolean) => void // no connection
}

/** Worth another try. 507 is a full disk, which does not go away by itself. */
export const isTemporary = (error: unknown) =>
  error instanceof ApiError && error.status !== 507 && (error.status === 0 || error.status === 408 || error.status === 429 || error.status >= 500)

/** Waits longer after each failure, but not when the browser reports a new connection. */
function pause(attempt: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const done = () => {
      clearTimeout(timer)
      removeEventListener('online', done)
      signal.removeEventListener('abort', done)
      if (signal.aborted) reject(signal.reason)
      else resolve()
    }
    const timer = setTimeout(done, Math.min(1000 * 2 ** attempt, LONGEST_WAIT))
    addEventListener('online', done)
    signal.addEventListener('abort', done)
  })
}

/** Repeats a request until the server answers. */
export async function persist<T>(run: () => Promise<T>, signal: AbortSignal, onWaiting: (waiting: boolean) => void): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    signal.throwIfAborted()
    try {
      const result = await run()
      if (attempt) onWaiting(false)
      return result
    } catch (error) {
      if (!isTemporary(error)) throw error
      onWaiting(true)
      await pause(attempt, signal)
    }
  }
}

async function read(file: File, start: number, length: number): Promise<ArrayBuffer> {
  try {
    return await file.slice(start, start + length).arrayBuffer()
  } catch {
    throw new Error('The file can no longer be read. It was moved, changed or deleted. Choose it again.')
  }
}

/** `confirmed` remembers the chunks that are known to be right, for the time after a pause. */
export async function transfer(file: File, state: UploadState, confirmed: Set<number>, to: Listener): Promise<Measurement> {
  const { signal } = to
  const sizeOf = (index: number) => Math.min(state.chunk_bytes, file.size - index * state.chunk_bytes)
  const moving = new Map<number, number>() // bytes of the chunks on their way
  const report = () => {
    let bytes = 0
    for (const i of confirmed) bytes += sizeOf(i)
    for (const n of moving.values()) bytes += n
    to.onSent(bytes)
  }

  // The file may have changed since, or it is another one that looks the same. Reading it
  // again is much faster than sending it again.
  const onServer = new Map(state.received.map((c) => [c.index, c.sha256]))
  for (const i of confirmed) if (!onServer.has(i)) confirmed.delete(i)
  report()
  const unchecked = [...onServer].filter(([i]) => !confirmed.has(i))
  if (unchecked.length) to.onChecking(true)
  for (const [i, expected] of unchecked) {
    signal.throwIfAborted()
    const found = expected && (await sha256Hex(await read(file, i * state.chunk_bytes, state.chunk_bytes)))
    if (!found || found === expected) confirmed.add(i)
    report()
  }
  if (unchecked.length) to.onChecking(false)

  async function send(index: number) {
    const start = index * state.chunk_bytes
    const digest = await sha256(await read(file, start, state.chunk_bytes))
    // Sent from the disk. With the bytes from the memory, the page would stand still while
    // the browser copies them.
    const body = file.slice(start, start + state.chunk_bytes)
    const path = `/measurements/uploads/${state.id}/chunks/${index}`
    const headers: Record<string, string> = digest ? { 'Content-Digest': contentDigest(digest) } : {}
    let damaged = 0
    let failed = false
    await persist(async () => {
      // A server that refuses the upload closes the connection, which looks like a network
      // problem from here. This small request shows the real reason.
      // The other reason that looks like one is a file that was changed or moved.
      if (failed) {
        await api.uploadState(state.id)
        await read(file, start, 1)
      }
      try {
        await putBytes(path, body, headers, (bytes) => { if (failed) to.onWaiting(false); moving.set(index, bytes); report() }, signal)
      } catch (error) {
        moving.delete(index)
        report()
        failed = true
        if (error instanceof ApiError && error.status === 422 && ++damaged < MOST_DAMAGED) throw new ApiError(0, error.message)
        throw error
      }
    }, signal, to.onWaiting)
    moving.delete(index)
    confirmed.add(index)
    report()
  }

  // The first chunk alone, because the server uses it to refuse files of a wrong type.
  const missing = Array.from({ length: state.total_chunks }, (_, i) => i).filter((i) => !confirmed.has(i))
  if (missing[0] === 0) await send(missing.shift()!)
  const others = new AbortController() // one failure stops the parallel chunks as well
  async function worker() {
    for (let i = missing.shift(); i !== undefined; i = missing.shift()) {
      others.signal.throwIfAborted()
      await send(i)
    }
  }
  try {
    await Promise.all(Array.from({ length: PARALLEL }, worker))
  } catch (error) {
    others.abort()
    throw error
  }
  return persist(() => api.completeUpload(state.id), signal, to.onWaiting)
}
