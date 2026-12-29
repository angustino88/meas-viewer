import { expect, it } from 'vitest'
import { kindOf } from './fileKinds'

it('knows what a file is by its name', () => {
  const kinds = ['Fcw.c', 'Fcw.H', 'a.cpp', 'a.hpp', 'Fcw.arxml.xml', 'limits.json', 'CMakeLists.txt', 'src.txt', 'Makefile', 'c', 'x.new'].map((x) => { const k = kindOf(x); return `${k.mark} ${k.color}` })
  expect(kinds).toEqual(['C blue', 'H purple', 'C+ pink', 'H+ purple', '<> green', '{} yellow', 'MK red', 'T grey', 'MK red', '· grey', '· grey'])
})
