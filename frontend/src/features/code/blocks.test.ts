import { expect, it } from 'vitest'
import { type Block, codePartsOf, fencesIn, otherPlaces, wordsIn } from './blocks'

const blocks = (text: string) => codePartsOf(text).filter((x): x is Block => x.kind === 'code')

it('finds the lines of a function that was read', () => {
  const text = 'Fcw/Fcw.c, lines 7 to 10, function Fcw_HasFault\n7: /* Req FCW-12:\n8:    both */\n9: \n10:   return a || b;\nCalled by Fcw_MainFunction (Fcw/Fcw.c:69)\nConstants in it, as they are in the code:\nA = 1 (Cfg/A.h:3)'
  const parts = codePartsOf(text)
  expect(parts.map((x) => x.kind)).toEqual(['code', 'text'])
  expect(parts[0]).toMatchObject({ path: 'Fcw/Fcw.c', place: 'Fcw/Fcw.c', head: ['', ', lines 7 to 10, function Fcw_HasFault'], line: 7, end: 10 })
  expect(blocks(text)[0]!.lines.map((x) => [x.line, x.text, x.comment])).toEqual([[7, '/* Req FCW-12:', false], [8, '   both */', true], [9, '', false], [10, '  return a || b;', false]])
  expect(parts[1]).toEqual({ kind: 'text', text: 'Called by Fcw_MainFunction (Fcw/Fcw.c:69)\nConstants in it, as they are in the code:\nA = 1 (Cfg/A.h:3)' })
})

it('finds each place of a search, also in a folder with a space', () => {
  const found = blocks('My Code/a.c, in f (something is written here):\n12: x = 1;\n30:  * of x */\n31: y = x;\n… and 2 more lines of it have these names.\nb.h:\n4: extern int x;')
  expect(found.map((x) => [x.path, x.head, x.line, x.end])).toEqual([['My Code/a.c', ['', ', in f (something is written here)'], 12, 12], ['b.h', ['', ''], 4, 4]])
  expect(found[0]!.lines.map((x) => x.comment)).toEqual([false, true, false])
})

it('marks what has changed, and only opens what is still there', () => {
  const [f, gone] = blocks('2 changes from version 2.3 to 2.4.1. Comments and spaces do not count:\nfunction f changed (Fcw/Fcw.c:8), +1 -1 lines\nf, Fcw/Fcw.c:\n  8: {\n- 10:   return a && b;\n+ 10:   return a || b;\n  20: }\nold.c, old.c:\n- 1: int x;')
  expect(f!.lines.map((x) => [x.mark, x.line, x.gap])).toEqual([['', 8, false], ['-', 10, false], ['+', 10, true], ['', 20, true]])
  expect([f!.head, f!.path, f!.line]).toEqual([['f, ', ''], 'Fcw/Fcw.c', 10])
  expect([gone!.head, gone!.path, gone!.line]).toEqual([['old.c, ', ''], 'old.c', null])
})

it('shows the conditions of a place that sets something', () => {
  const parts = codePartsOf('X is set at 2 places. One is only reached when all its conditions are true:\nP1 a/B.c:30 in f: = ON\n  … 2 conditions before these, see the code\n  27: not (Level == NONE)\nP2 a/B.c:40 in g: = ON\n  always, when the function runs')
  expect(parts.map((x) => x.kind)).toEqual(['text', 'code', 'text'])
  expect(parts[1]).toMatchObject({ path: 'a/B.c', place: 'a/B.c:30', head: ['P1 ', ' in f: = ON\n… 2 conditions before these, see the code'], line: 30, lines: [{ line: 27, text: 'not (Level == NONE)' }] })
})

it('does not repeat the places of its blocks', () => {
  const text = 'a.c, in f:\n3: x;\n4: y;\nP1 b.c:9 in g: = ON\n  7: a > b'
  expect(otherPlaces([['a.c', 4], ['a.c', 5], ['b.c', 9], ['c.c', 3]].map(([path, line]) => ({ path: String(path), line: Number(line) })), text)).toEqual([{ path: 'a.c', line: 5 }, { path: 'c.c', line: 3 }])
})

it('leaves other results as they are', () => {
  const text = 'At 61 s:\n1. Fcw/Fcw.c:10 `return a;` as S1 == 1 (Radar_Fail is 1): true. It is true: 60 s to 66 s\n\nTime: 12:30'
  expect(codePartsOf(text)).toEqual([{ kind: 'text', text }])
})

it('finds places and code in a sentence', () => {
  expect(wordsIn('See Fcw.c:10, `a || b` and `Fcw/Fcw.c:12`.', ['Fcw/Fcw.c', 'Aeb/Aeb.c'])).toEqual([
    { kind: 'text', text: 'See ' }, { kind: 'place', text: 'Fcw.c:10', path: 'Fcw/Fcw.c', line: 10 }, { kind: 'text', text: ', ' }, { kind: 'code', text: 'a || b' },
    { kind: 'text', text: ' and ' }, { kind: 'place', text: 'Fcw/Fcw.c:12', path: 'Fcw/Fcw.c', line: 12 }, { kind: 'text', text: '.' },
  ])
})

it('does not lead to a file that nobody has seen', () => {
  expect(wordsIn('In other.c:3 or Fcw.c:1, at 12:30', ['a/Fcw.c', 'b/Fcw.c'])).toEqual([{ kind: 'text', text: 'In other.c:3 or Fcw.c:1, at 12:30' }])
  const places = (text: string) => wordsIn(text, [], true).flatMap((x) => (x.kind === 'place' ? [`${x.path}|${x.line}`] : []))
  expect(places('Called by f (My Code/a.c:3), g (b.c:4)')).toEqual(['My Code/a.c|3', 'b.c|4'])
  expect(places('function f removed (it was at Fcw/Old.c:3), +0 -4 lines')).toEqual([])
})

it('finds code between fences', () => {
  expect(fencesIn('Use this:\n```c\nif (a)\n  b();\n```\nThen test.')).toEqual([{ fence: false, text: 'Use this:\n' }, { fence: true, text: 'if (a)\n  b();' }, { fence: false, text: 'Then test.' }])
  expect(fencesIn('no code')).toEqual([{ fence: false, text: 'no code' }])
})
