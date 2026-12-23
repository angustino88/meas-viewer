import { afterEach, beforeEach, expect, it, type Mock, vi } from 'vitest'
import { ApiError, api, putBytes } from '../../api/client'
import type { Measurement, UploadState } from '../../api/types'
import { sha256Hex } from './digest'
import { type Listener, transfer } from './transfer'

vi.mock('../../api/client', async (original) => ({
  ...(await original<typeof import('../../api/client')>()),
  putBytes: vi.fn(),
  api: { uploadState: vi.fn(), completeUpload: vi.fn() },
}))

const file = new File(['aaabbbccc', 'd'], 'x.asc')
const state = (received: UploadState['received'] = []): UploadState => ({ status: 'uploading', id: 'm', chunk_bytes: 3, total_chunks: 4, received })
const put = vi.mocked(putBytes)
const sentChunks = () => put.mock.calls.map(([path]) => Number(path.split('/').at(-1)))
let control: AbortController
let to: Listener & { onSent: Mock<Listener['onSent']>; onWaiting: Mock<Listener['onWaiting']> }

beforeEach(() => {
  vi.useFakeTimers()
  const events = new EventTarget()
  vi.stubGlobal('addEventListener', events.addEventListener.bind(events))
  vi.stubGlobal('removeEventListener', events.removeEventListener.bind(events))
  vi.stubGlobal('dispatchEvent', events.dispatchEvent.bind(events))
  control = new AbortController()
  to = { signal: control.signal, onSent: vi.fn<Listener['onSent']>(), onWaiting: vi.fn<Listener['onWaiting']>(), onChecking: vi.fn() }
  put.mockReset().mockResolvedValue()
  vi.mocked(api.uploadState).mockReset().mockResolvedValue(state())
  vi.mocked(api.completeUpload).mockReset().mockResolvedValue({ id: 'm' } as Measurement)
})
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

const { setTimeout: realTimeout } = globalThis // from before the timers are faked

/** Runs until it is done, however long it waits in between. Checksums take real time, so that has to pass too. */
async function finish<T>(promise: Promise<T>): Promise<T> {
  let done = false
  promise.then(() => { done = true }, () => { done = true })
  while (!done) {
    await vi.advanceTimersByTimeAsync(1000)
    await new Promise((next) => realTimeout(next))
  }
  return promise
}
const offline = new ApiError(0, 'offline')

it('sends the first chunk alone and then the others, each with its checksum', async () => {
  let release = () => {}
  put.mockImplementationOnce(() => new Promise((r) => { release = r }))
  const result = transfer(file, state(), new Set(), to)
  await vi.waitFor(() => expect(put).toHaveBeenCalled())
  await vi.advanceTimersByTimeAsync(5000)
  expect(sentChunks()).toEqual([0]) // a file of a wrong type stops here
  release()
  await finish(result)
  // Several are on their way at once, so their order can change.
  expect(sentChunks().sort()).toEqual([0, 1, 2, 3])
  expect(put.mock.calls.every(([, , headers]) => headers['Content-Digest']!.startsWith('sha-256=:'))).toBe(true)
  expect(put.mock.calls[sentChunks().indexOf(3)]![1].size).toBe(1)
  expect(to.onSent).toHaveBeenLastCalledWith(10)
})

it('waits for the connection as long as it takes', async () => {
  let failures = 20
  put.mockImplementation(async () => { if (failures-- > 0) throw offline })
  await finish(transfer(file, state(), new Set(), to))
  expect(api.completeUpload).toHaveBeenCalledOnce()
  expect(to.onWaiting).toHaveBeenCalledWith(true)
  expect(to.onWaiting).toHaveBeenLastCalledWith(false)
})

it('goes on immediately when the browser is online again', async () => {
  put.mockRejectedValueOnce(offline).mockRejectedValueOnce(offline).mockRejectedValueOnce(offline)
  const result = transfer(file, state(), new Set(), to)
  for (const n of [1, 2, 3, 4]) {
    await vi.waitFor(() => expect(put.mock.calls.length).toBeGreaterThanOrEqual(n), { interval: 0 }).catch(() => {})
    await vi.advanceTimersByTimeAsync(10) // much less than any waiting time
    dispatchEvent(new Event('online'))
  }
  await vi.advanceTimersByTimeAsync(10)
  await vi.waitFor(() => expect(api.completeUpload).toHaveBeenCalled())
  await result
})

it('stops when the file was moved in the middle, which looks like a lost connection', async () => {
  const moved = new File(['aaabbbccc', 'd'], 'x.asc')
  put.mockImplementation(async () => {
    vi.spyOn(moved, 'slice').mockReturnValue({ arrayBuffer: () => Promise.reject(new DOMException('', 'NotReadableError')) } as unknown as Blob)
    throw offline
  })
  await expect(finish(transfer(moved, state(), new Set(), to))).rejects.toThrow('can no longer be read')
})

it('stops when the server refuses the upload behind a closed connection', async () => {
  put.mockRejectedValue(offline)
  vi.mocked(api.uploadState).mockRejectedValue(new ApiError(404, 'This upload was stopped.'))
  await expect(finish(transfer(file, state(), new Set(), to))).rejects.toThrow('stopped')
  expect(put).toHaveBeenCalledOnce()
})

it.each([400, 401, 413, 507])('does not repeat what the server refuses with %i', async (status) => {
  put.mockRejectedValue(new ApiError(status, 'no'))
  await expect(finish(transfer(file, state(), new Set(), to))).rejects.toThrow('no')
  expect(put).toHaveBeenCalledOnce()
})

it('sends a damaged chunk again, but not for ever', async () => {
  const damaged = new ApiError(422, 'damaged')
  put.mockRejectedValueOnce(damaged)
  await finish(transfer(file, state(), new Set(), to))
  expect(sentChunks().filter((i) => i === 0)).toHaveLength(2)

  put.mockReset().mockRejectedValue(damaged)
  await expect(finish(transfer(file, state(), new Set(), to))).rejects.toThrow('damaged')
  expect(put).toHaveBeenCalledTimes(5)
})

it('sends only what is missing, and what is different on the server', async () => {
  const right = await sha256Hex(new TextEncoder().encode('bbb'))
  const received = [{ index: 1, sha256: right }, { index: 2, sha256: '0'.repeat(64) }, { index: 3, sha256: null }]
  await finish(transfer(file, state(received), new Set(), to))
  expect(sentChunks()).toEqual([0, 2])
})

it('does not trust its own memory when the server has lost a chunk', async () => {
  await finish(transfer(file, state([{ index: 0, sha256: null }]), new Set([0, 1, 2, 3]), to))
  expect(sentChunks().sort()).toEqual([1, 2, 3])
})

it('can be paused while it waits', async () => {
  put.mockRejectedValue(offline)
  const result = transfer(file, state(), new Set(), to)
  result.catch(() => {})
  await vi.advanceTimersByTimeAsync(2500)
  control.abort()
  await expect(result).rejects.toThrow()
  expect(api.completeUpload).not.toHaveBeenCalled()
})

it('completes again when the answer was lost', async () => {
  vi.mocked(api.completeUpload).mockRejectedValueOnce(offline)
  await finish(transfer(file, state(), new Set(), to))
  expect(api.completeUpload).toHaveBeenCalledTimes(2)
})
