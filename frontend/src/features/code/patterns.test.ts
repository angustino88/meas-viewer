import { expect, it } from 'vitest'
import { fitting, isImported, patternFor, patternsIn, typesOf } from './patterns'

const fits = (pattern: string, path: string) => !!fitting([pattern], path)

it('fits to names anywhere, and to paths from the beginning', () => {
  for (const path of ['test', 'test/a.c', 'src/Test/a.c', 'src/test']) expect(fits('test', path), path).toBe(true)
  for (const path of ['tests/a.c', 'src/my_test/a.c', 'latest']) expect(fits('test', path), path).toBe(false)
  expect([fits('*.xml', 'a/b.xml'), fits('*.xml', 'a/b.xmlx'), fits('*_test.?', 'a/x_test.c')]).toEqual([true, false, true])
  expect([fits('libs/common', 'libs/common/a.h'), fits('libs/common/', 'libs/common'), fits('libs/common', 'x/libs/common/a.h'), fits('libs/*', 'libs/a/b.c')]).toEqual([true, true, false, true])
  expect([fits('src/**/gen', 'src/gen/a.c'), fits('src/**/gen', 'src/x/y/gen/a.c'), fits('src/*/gen', 'src/x/y/gen/a.c'), fits('**/gen', 'gen/a.c')]).toEqual([true, true, false, true])
  expect(fits('a.c', 'abc'), 'a dot is a dot').toBe(false)
  expect(fits('(a+)[', '(a+)[')).toBe(true)
})

it('reads several patterns', () => {
  expect(patternsIn(' *.c, , test ,/,')).toEqual(['*.c', 'test'])
  for (const path of ['README.md', 'a/b.c', 'a/b,c/d (1).c']) {
    expect(patternsIn(patternFor(path))).toHaveLength(1)
    expect(fits(patternFor(path), path)).toBe(true)
  }
  expect(fits(patternFor('README.md'), 'docs/README.md')).toBe(false)
})

it('imports what is included and not excluded', () => {
  const rules = { include: ['*.c', '*.h'], exclude: ['test', 'a/old.c'] }
  expect(['a/b.c', 'a/b.xml', 'a/test/b.c', 'a/old.c'].filter((f) => isImported(rules, f))).toEqual(['a/b.c'])
  expect(isImported({ include: [], exclude: [] }, 'a/b.xml')).toBe(true)
})

it('counts the types', () => {
  expect(typesOf(['a.c', 'b/C.C', 'x.h', 'Makefile', 'a.b/Makefile'])).toEqual([{ pattern: '*.c', files: 2 }, { pattern: '*.h', files: 1 }])
})
