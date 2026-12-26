import { expect, it } from 'vitest'
import type { Measurement } from '../../api/types'
import { describe, origin, unpacked } from './archive'

const file = (archive_id: string | null, status: string, progress = 0) => ({ id: status, archive_id, status, progress, format: 'mf4' }) as Measurement

it('names the place of a recording in its ZIP', () => {
  expect(origin({ archive_path: 'drives.zip/monday/a.mf4' })).toBe('drives.zip/monday')
  expect(origin({ archive_path: 'drives.zip/a.mf4' })).toBe('drives.zip')
  expect(origin({ archive_path: null })).toBeNull()
})

it('follows the recordings of a ZIP until all of them are done', () => {
  const others = [file(null, 'INDEXING'), file('other', 'READY')]
  const reading = unpacked('zip', [...others, file('zip', 'READY'), file('zip', 'INDEXING', 0.5), file('zip', 'QUEUED')])
  expect(reading).toMatchObject({ count: 3, ready: 1, done: false, progress: 0.5, only: null })
  expect(describe(reading)).toBe('Unpacked, 1 of 3 recordings ready')
  expect(describe(unpacked('zip', [file('zip', 'READY'), file('zip', 'FAILED')]))).toBe('1 of 2 recordings ready, 1 could not be read')
  const one = unpacked('zip', [file('zip', 'READY')])
  expect(one.only?.status).toBe('READY')
  expect(describe(one)).toBe('1 recording ready')
  // Their videos are not recordings
  expect(unpacked('zip', [file('zip', 'READY'), { ...file('zip', 'INDEXING'), format: 'avi' }])).toMatchObject({ count: 1, done: true })
  // Only DBC files in it, or the user has deleted the recordings since.
  expect(unpacked('zip', others)).toMatchObject({ count: 0, done: true, progress: 1 })
})
