import { beforeEach, expect, it, vi } from 'vitest'
import { api } from '../../api/client'
import type { Measurement } from '../../api/types'
import { sortFiles } from './sort'
import { transfer } from './transfer'
import { addFiles, continueUpload, Meter, pauseUpload, stopUpload, totals, uploadAnyway, useUploads } from './uploads'

vi.mock('./transfer', async (original) => ({ ...(await original<typeof import('./transfer')>()), transfer: vi.fn() }))
vi.mock('../../api/client', async (original) => ({
  ...(await original<typeof import('../../api/client')>()),
  api: { startUpload: vi.fn(), uploadState: vi.fn(), uploadDatabase: vi.fn(), remove: vi.fn() },
}))

const file = (name: string, content = 'date') => new File([content], name, { lastModified: 1 })
const phases = () => useUploads.getState().uploads.map((u) => u.phase)
const settle = () => new Promise((r) => setTimeout(r, 20))
let ends: Record<string, () => void>

beforeEach(() => {
  useUploads.setState({ uploads: [] })
  ends = {}
  let n = 0
  vi.mocked(api.startUpload).mockReset().mockImplementation(async () => ({ status: 'uploading', id: `m${n++}`, chunk_bytes: 9, total_chunks: 1, received: [] }))
  vi.mocked(api.uploadState).mockReset().mockImplementation(async (id) => ({ status: 'uploading', id, chunk_bytes: 9, total_chunks: 1, received: [] }))
  vi.mocked(api.remove).mockReset().mockResolvedValue(undefined)
  vi.mocked(api.uploadDatabase).mockReset()
  vi.mocked(transfer).mockReset().mockImplementation((f, _s, _c, { signal }) => new Promise((resolve, reject) => {
    ends[f.name] = () => resolve({} as Measurement)
    signal.addEventListener('abort', () => reject(signal.reason))
  }))
})

it('sends two files at a time and the others when there is room', async () => {
  await addFiles(['a.mf4', 'b.blf', 'c.asc', 'd.mdf'].map((n) => file(n)), 'w')
  await settle()
  expect(phases()).toEqual(['uploading', 'uploading', 'queued', 'queued'])
  ends['a.mf4']!()
  await settle()
  expect(phases()).toEqual(['sent', 'uploading', 'uploading', 'queued'])
})

it('gives the place of a paused file to the next one, and continues the same upload', async () => {
  await addFiles(['a.mf4', 'b.mf4', 'c.mf4'].map((n) => file(n)), 'w')
  await settle()
  const [a] = useUploads.getState().uploads
  pauseUpload(a!.key)
  await settle()
  expect(phases()).toEqual(['paused', 'uploading', 'uploading'])
  continueUpload(a!.key)
  await settle()
  expect(phases()).toEqual(['queued', 'uploading', 'uploading'])
  ends['b.mf4']!()
  await settle()
  expect(phases()).toEqual(['uploading', 'sent', 'uploading'])
  expect(api.uploadState).toHaveBeenCalledWith(a!.id)
  expect(api.startUpload).toHaveBeenCalledTimes(3)
})

it('deletes a stopped upload on the server, but not a finished one', async () => {
  await addFiles([file('a.mf4'), file('b.mf4')], 'w')
  await settle()
  const [a, b] = useUploads.getState().uploads
  ends['b.mf4']!()
  await settle()
  await stopUpload(a!.key)
  await stopUpload(b!.key)
  expect(vi.mocked(api.remove).mock.calls).toEqual([[a!.id]])
  expect(phases()).toEqual([])
})

it('asks before it uploads the same file again', async () => {
  vi.mocked(api.startUpload).mockResolvedValueOnce({ status: 'duplicate', measurement: { id: 'old' } as Measurement })
  await addFiles([file('a.mf4')], 'w')
  await settle()
  expect(phases()).toEqual(['duplicate'])
  uploadAnyway(useUploads.getState().uploads[0]!.key)
  await settle()
  expect(phases()).toEqual(['uploading'])
  expect(api.startUpload).toHaveBeenLastCalledWith(expect.objectContaining({ allow_duplicate: true }))
})

it('ignores a file that is already in the queue and explains what it cannot use', async () => {
  vi.mocked(api.uploadDatabase).mockRejectedValueOnce(new Error('not a DBC'))
  const problems = await addFiles([file('a.mf4'), file('x.exe'), file('empty.blf', ''), file('bad.dbc')], 'w')
  expect(problems).toEqual(['x.exe: only MF4, MDF, BLF, ASC, BS, BYTESOUP, ZIP, DBC, ARXML, KCD, SYM and video files can be used', 'empty.blf is empty', 'bad.dbc: not a DBC'])
  await addFiles([file('a.mf4')], 'w')
  await settle()
  expect(phases()).toEqual(['uploading'])
})

it('sends a video to the recording that the user has chosen, also when it was used before', async () => {
  await addFiles([file('a.AVI')], 'w', null, 'm7')
  await settle()
  expect(api.startUpload).toHaveBeenLastCalledWith(expect.objectContaining({ video_of: 'm7', allow_duplicate: true }))
  await addFiles([file('b.mp4')], 'w')
  await settle()
  expect(api.startUpload).toHaveBeenLastCalledWith(expect.objectContaining({ video_of: null, allow_duplicate: false }))
})

it('shows a failure and starts the next file', async () => {
  vi.mocked(transfer).mockRejectedValueOnce(new Error('No space'))
  await addFiles([file('a.mf4')], 'w')
  await settle()
  expect(useUploads.getState().uploads[0]).toMatchObject({ phase: 'failed', error: 'No space' })
  expect(totals(useUploads.getState().uploads).count).toBe(0)
})

it('measures the speed of the last seconds', () => {
  const meter = new Meter()
  expect(meter.add(0, 0)).toBeNull()
  expect(meter.add(1000, 1000)).toBe(1000)
  for (let t = 2; t <= 20; t++) meter.add(1000 + (t - 1) * 5000, t * 1000)
  expect(meter.add(1000 + 20 * 5000, 21_000)).toBe(5000) // nothing left of the slow start
})

it('sorts names as people do and files without a value last', () => {
  const list = [{ filename: 'drive10', duration_ns: null }, { filename: 'Drive2', duration_ns: 5 }, { filename: 'drive1', duration_ns: 9 }] as Measurement[]
  const by = (by: 'name' | 'length', down: boolean) => sortFiles(list, { by, down }).map((m) => m.filename)
  expect(by('name', false)).toEqual(['drive1', 'Drive2', 'drive10'])
  expect(by('length', false)).toEqual(['Drive2', 'drive1', 'drive10'])
  expect(by('length', true)).toEqual(['drive1', 'Drive2', 'drive10'])
  const types = [['b', 'mf4'], ['c', 'blf'], ['a', 'mf4']].map(([filename, format]) => ({ filename, format })) as Measurement[]
  expect(sortFiles(types, { by: 'format', down: true }).map((m) => m.filename)).toEqual(['a', 'b', 'c']) // the same type by name
})

it('sends each file to the workspace that was open when it was added', async () => {
  await addFiles([file('a.mf4'), file('x.dbc')], 'one')
  await addFiles([file('a.mf4')], 'one') // is on its way already
  await addFiles([file('a.mf4')], 'two')
  await settle()
  // Both are read at the same time, so either can be the first to start.
  expect(vi.mocked(api.startUpload).mock.calls.map(([body]) => body.workspace_id).sort()).toEqual(['one', 'two'])
  expect(api.uploadDatabase).toHaveBeenCalledWith('one', expect.objectContaining({ name: 'x.dbc' }))
})
