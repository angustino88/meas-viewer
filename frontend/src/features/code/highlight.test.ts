import { expect, it } from 'vitest'
import { insideComment, isCode, isConstant, tokens } from './highlight'

const kinds = (line: string, comment = false) => tokens(line, comment).filter((t) => t.kind).map((t) => `${t.kind}:${t.text}`)

it('knows what the parts of a line are', () => {
  expect(kinds('  if ((Ttc < 1.4f) && Aeb_IsAllowed(x))  // "why"')).toEqual(['word:if', 'name:Ttc', 'number:1.4f', 'call:Aeb_IsAllowed', 'name:x', 'comment:// "why"'])
  expect(kinds('#define ID (0x501U) /* the message */')).toEqual(['macro:#define', 'name:ID', 'number:0x501U', 'comment:/* the message */'])
  expect(kinds('char c = \'"\'; f("a // b", x1);')).toEqual(['word:char', 'name:c', 'string:\'"\'', 'call:f', 'string:"a // b"', 'name:x1'])
  expect(kinds('still open */ int i;', true)).toEqual(['comment:still open */', 'word:int', 'name:i'])
  expect(kinds('all of it', true)).toEqual(['comment:all of it'])
})

it('knows a constant by its letters', () => {
  expect(['ASSIST_ACTIVE', 'TRUE', 'A2_', 'Fcw_State_en', 'Ttc', 'x', 'ID', 'S1'].map(isConstant)).toEqual([true, true, true, false, false, false, false, false])
})

it('never loses a letter', () => {
  for (const line of ['', '\t x += .5e-3;', '"not closed', "it's", '#', '/* open', 'a->b[3]\\', 'ü = "ä"; $x @y']) {
    expect(tokens(line).map((t) => t.text).join('')).toBe(line)
    expect(tokens(line, true).map((t) => t.text).join('')).toBe(line)
  }
})

it('finds the lines that begin in a comment', () => {
  const text = 'a /* one\ntwo\nthree */ b\nc // no /*\n"/*"\nd\n/* open\nto the end'
  expect([...insideComment(text)]).toEqual([1, 2, 7])
  expect(insideComment('/* a */\n/* b\n*/\nx')).toEqual(new Set([2]))
})

it('colors only C and C++', () => {
  expect(['a/B.C', 'x.hpp', 'x.a2l', 'Makefile'].map(isCode)).toEqual([true, true, false, false])
})
