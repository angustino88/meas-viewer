import { expect, it } from 'vitest'
import type { Folder, Measurement } from '../../api/types'
import { allTags, listed, readTags } from './folders'

const folder = (id: string, name: string, ...tags: string[]): Folder => ({ id, name, color: 'blue', tags })
const file = (filename: string, folder_id: string | null = null) => ({ filename, folder_id, archive_path: null, owner: 'Ann', uploaded_by: null }) as unknown as Measurement
const winter = folder('w', 'Winter tests', 'Sweden', 'ABS'), brakes = folder('b', 'Brakes', 'abs')
const files = [file('loose.blf'), file('ice.mf4', 'w'), file('stop.mf4', 'b'), file('lost.asc', 'deleted meanwhile')]
const list = (asked: Partial<Parameters<typeof listed>[2]>) => {
  const found = listed([winter, brakes], files, { open: null, tag: null, search: '', filtered: false, ...asked })
  return [found.folders.map((f) => f.id).join(), found.files.map((m) => m.filename.split('.')[0]).join()]
}

it('reads tags as they were typed, each once', () => {
  expect(readTags(' Sweden,  ABS  test ,, abs test, x')).toEqual(['Sweden', 'ABS test', 'x'])
  expect(allTags([winter, brakes, folder('c', 'C', 'Zoo', 'alpha')])).toEqual(['ABS', 'alpha', 'Sweden', 'Zoo'])
})

it('shows the folders and what is in none, or what is in one', () => {
  expect(list({})).toEqual(['w,b', 'loose,lost'])
  expect(list({ open: winter })).toEqual(['', 'ice'])
})

it('shows what belongs to a tag', () => {
  expect(list({ tag: 'ABS' })).toEqual(['w,b', 'ice,stop'])
  expect(list({ tag: 'sweden' })).toEqual(['w', 'ice'])
})

it('filters in all folders, and shows only those with something in it', () => {
  const [ice] = files.filter((m) => m.filename === 'ice.mf4')
  const found = (open: Folder | null) => listed([winter, brakes], [ice!], { open, tag: null, search: '', filtered: true })
  expect(found(null)).toEqual({ folders: [winter], files: [ice] })
  expect(found(brakes)).toEqual({ folders: [], files: [] })
})

it('searches in all folders, also when one is open', () => {
  expect(list({ search: 'STOP', open: winter })).toEqual(['', 'stop'])
  expect(list({ search: 'sweden' })).toEqual(['w', 'ice'])
  expect(list({ search: 'mf4', tag: 'Sweden' })).toEqual(['', 'ice'])
})
