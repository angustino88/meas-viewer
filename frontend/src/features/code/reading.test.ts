import { expect, it } from 'vitest'
import { tokens } from './highlight'
import { rowsOf } from './folders'
import { between, cut, findIn, hitFrom, lineIn, moveCursor, openAtFirst, rangesIn, treeOfPaths, wordsOf, wordsPattern } from './reading'

const found = (line: string, text: string) => rangesIn(line, wordsPattern(wordsOf(text))).map((r) => line.slice(r.from, r.to))

it('marks what the server has found', () => {
  expect(found('Fcw_State_en = FCW_STATE;', 'fcw_state')).toEqual(['Fcw_State', 'FCW_STATE'])
  expect(found('Aeb_Set(Aeb_State, Acc);', 'Aeb_*')).toEqual(['Aeb_Set', 'Aeb_State'])
  expect(found('if (id == 0x501U || id == 1281 || id == 12810 || id == 0x5012)', '0x501')).toEqual(['0x501U', '1281'])
  expect(found('a.b(c+1)', '(a.b), c+1; x')).toEqual(['a.b', 'c+1'])
  expect(found('anything', ' * ')).toEqual([])
  expect(wordsPattern([])).toBeNull()
})

it('cuts a line where a hit begins, and keeps the whole name and every letter', () => {
  const line = '  Fcw_State_en = GetState(x); // State'
  const pieces = cut(tokens(line), [{ from: 6, to: 11 }, { from: 20, to: 25, now: true }])
  expect(pieces.map((p) => p.text).join('')).toBe(line)
  expect(pieces.filter((p) => p.hit).map((p) => [p.text, p.name, p.hit])).toEqual([['State', 'Fcw_State_en', 'hit'], ['State', 'GetState', 'now']])
  const across = cut(tokens('a = b'), [{ from: 0, to: 5 }])
  expect(across.every((p) => p.hit === 'hit')).toBe(true)
  expect(cut(tokens(''), [])).toEqual([])
})

it('finds each place in a file, and lines by their number', () => {
  const lines = ['State State', '', 'a.state', 'axstate']
  expect(findIn(lines, 'state').map((h) => [h.line, h.from])).toEqual([[1, 0], [1, 6], [3, 2], [4, 2]])
  expect(findIn(lines, 'a.s').length).toBe(1)
  expect(findIn(lines, '')).toEqual([])
  const hits = findIn(lines, 'state')
  expect([hitFrom(hits, 1), hitFrom(hits, 2), hitFrom(hits, 9), hitFrom([], 1)]).toEqual([0, 2, 0, 0])
  expect([':12', ': 0', ':999', '12', ':x', ':'].map((x) => lineIn(x, 100))).toEqual([12, 1, 100, null, null, null])
})

it('copies with all lines, also those that are not in the page', () => {
  const lines = ['first', '\tsecond', '', 'fourth']
  expect(between(lines, { line: 1, column: 2 }, { line: 4, column: 3 })).toBe('rst\n\tsecond\n\nfou')
  expect(between(lines, { line: 4, column: 3 }, { line: 1, column: 2 })).toBe('rst\n\tsecond\n\nfou')
  expect(between(lines, { line: 2, column: 4 }, { line: 2, column: 1 })).toBe('sec')
  expect(between(lines, { line: 1, column: 0 }, { line: 2, column: 0 })).toBe('first\n')
})

it('shows the files as a tree', () => {
  const small = ['b/x.c', 'a.c', 'b/c/y.c']
  const root = treeOfPaths(small)
  expect(rowsOf(root, 'P', openAtFirst(root, 3)).map((r) => `${r.depth} ${r.name}`)).toEqual(['0 P', '1 b', '2 c', '3 y.c', '2 x.c', '1 a.c'])
  const large = treeOfPaths(Array.from({ length: 100 }, (_, i) => `top/src/m${i % 2}/f${i}.c`))
  expect([...openAtFirst(large, 100)]).toEqual(['', 'top', 'top/src'])
})

it('goes from name to name with the keys', () => {
  const all = [['a', 'b'], [], ['c']]
  const go = (line: number, name: number, how: { by?: number; down?: number }) => { const x = moveCursor((n) => all[n - 1]!, 3, { line, name }, how); return `${x.line}:${x.name}` }
  expect([go(1, 0, { by: 1 }), go(1, 1, { by: 1 }), go(3, 0, { by: -1 }), go(3, 0, { by: 1 })]).toEqual(['1:1', '3:0', '1:1', '3:0'])
  expect([go(1, 1, { down: 1 }), go(3, 0, { down: -1 }), go(1, 0, { down: -1 })]).toEqual(['3:0', '1:0', '1:0'])
})
