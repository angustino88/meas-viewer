import { expect, it } from 'vitest'
import type { BoardRow } from '../../api/types'
import { addPictures, addressOf, columnsOf, nameIn, newsText, NO_FILTER, readFeedback, STATES, whereFrom } from './feedback'

const row = (title: string, more: Partial<BoardRow> = {}): BoardRow => ({
  id: title, number: 1, kind: 'bug', title, state: 'new', by: 'Ann', mine: false, unseen: false, comments: 0, created_at: '2026-01-01', updated_at: '2026-01-01',
  priority: 'normal', assigned_to_id: null, assigned_to: null, waiting: false, ...more,
})
const titles = (rows: BoardRow[], filter = {}) => Object.fromEntries(columnsOf(rows, { ...NO_FILTER, ...filter }).filter((x) => x.rows.length).map((x) => [x.state, x.rows.map((r) => r.title)]))

it('shows what waits first, then the most urgent, then the oldest', () => {
  const rows = [row('young', { created_at: '2026-01-05' }), row('old'), row('low', { priority: 'low' }), row('high', { priority: 'high', created_at: '2026-01-09' }), row('waits', { priority: 'low', waiting: true })]
  expect(titles(rows)).toEqual({ new: ['waits', 'high', 'old', 'young', 'low'] })
  expect(columnsOf(rows, NO_FILTER).map((x) => x.state)).toEqual(Object.keys(STATES))
})

it('shows the last one first when it is done', () => {
  const rows = [row('first', { state: 'done', priority: 'high' }), row('last', { state: 'done', updated_at: '2026-02-01' })]
  expect(titles(rows)).toEqual({ done: ['last', 'first'] })
})

it('finds requests by their words, their kind and who works on them', () => {
  const rows = [row('Dark curves', { by: 'Bob', number: 12 }), row('Curves as PDF', { kind: 'feature', assigned_to_id: 'c', assigned_to: 'Carla', state: 'active' })]
  expect(titles(rows, { search: ' curves  bob ' })).toEqual({ new: ['Dark curves'] })
  expect(titles(rows, { search: 'fb-12' })).toEqual({ new: ['Dark curves'] })
  expect(titles(rows, { search: 'carla' })).toEqual({ active: ['Curves as PDF'] })
  expect(titles(rows, { kind: 'feature' })).toEqual({ active: ['Curves as PDF'] })
  expect(titles(rows, { who: 'c' })).toEqual({ active: ['Curves as PDF'] })
  expect(titles(rows, { who: 'nobody' })).toEqual({ new: ['Dark curves'] })
})

it('has an address for the lists and each request', () => {
  for (const [board, one] of [[false, null], [true, null], [false, 'FB-12'], [true, 'FB-12']] as const) expect(readFeedback(addressOf(board, one ?? undefined))).toEqual({ board, name: one })
  expect(readFeedback('#/feedback/other')).toBeNull()
  expect(readFeedback('#/')).toBeNull()
})

it('knows when somebody searches for a number', () => {
  for (const text of ['FB-12', ' fb-12 ', 'fb12', '12', '012']) expect(nameIn(text)).toBe('FB-12')
  for (const text of ['', 'fb-', '12 V', 'curves 12']) expect(nameIn(text)).toBeNull()
})

it('sends only an address that the server takes', () => {
  expect(whereFrom('#/m/1', '2026-12-25T10:20:30.000Z', 'Firefox')).toEqual({ page: '#/m/1', about: 'Version of 2026-12-25 10:20 UTC. Firefox' })
  expect(whereFrom('', '', '').page).toBe('')
  expect(whereFrom(`#/${'a'.repeat(500)}`, '', 'b'.repeat(900))).toMatchObject({ page: '' })
  expect(whereFrom('', '', 'b'.repeat(900)).about).toHaveLength(500)
})

it('says what is new', () => {
  expect(newsText({ answers: 0, board: null })).toBe('')
  expect(newsText({ answers: 0, board: 0 })).toBe('')
  expect(newsText({ answers: 1, board: 3 })).toBe('1 of your requests updated, 3 to look at on the board')
})

it('adds pictures up to the limits, and says what is missing', () => {
  const file = (name: string, type = 'image/png', size = 10) => Object.defineProperty(new File([], name, { type }), 'size', { value: size })
  const [a, b] = [file('a'), file('b', 'image/webp')]
  expect(addPictures([a], [b])).toEqual({ pictures: [a, b], problem: '' })
  expect(addPictures([a], [file('c', 'application/pdf'), b])).toEqual({ pictures: [a, b], problem: 'Only PNG, JPEG and WebP pictures can be added.' })
  expect(addPictures([], [file('c', 'image/png', 5_000_001), file('d', 'image/png', 5_000_000)])).toMatchObject({ pictures: [{ name: 'd' }], problem: 'A picture can have 5 MB.' })
  expect(addPictures([a, a, a, a], [a, b])).toEqual({ pictures: [a, a, a, a, a], problem: 'You can add 5 pictures at once.' })
})
