import { expect, it } from 'vitest'
import { DEVELOPER, fileOf, outside, pictureOf, readDeveloper } from './developer'
import { type Block, findSections, plain } from './manual'

const { sections } = DEVELOPER
const all = sections.flatMap((s) => s.blocks)
const textsOf = (b: Block) => (b.type === 'code' ? [] : 'text' in b ? [b.text] : 'items' in b ? b.items : 'rows' in b ? [b.head, ...b.rows].flat() : 'caption' in b ? [b.caption] : [])

it('reads a text that is written for GitHub', () => {
  const { title, intro, sections: [one, two] } = readDeveloper('# A page\n\nWhat it\nis for.\n\nContents: [One](#one)\n\n## One, and `x`\n\n![A picture](../pictures/one.png)\n\n```bash\n# not a heading\nls\n```\n\n### Two\n\nText\n')
  expect([title, intro]).toEqual(['A page', 'What it is for.'])
  expect(one).toMatchObject({ id: 'one-and-x', number: '1', blocks: [{ type: 'picture', name: 'one', caption: 'A picture' }, { type: 'code', text: '# not a heading\nls' }] })
  expect(two).toMatchObject({ id: 'two', number: '1.1', chapter: 'one-and-x' })
})

it('shows the whole page', () => {
  expect(DEVELOPER.title).toBe('Meadas for developers')
  expect(sections.length).toBeGreaterThan(15)
  expect(new Set(sections.map((s) => s.id)).size).toBe(sections.length)
  for (const b of all) {
    if (b.type === 'table') for (const row of b.rows) expect(row, row.join(' | ')).toHaveLength(b.head.length)
    if (b.type === 'picture') expect(pictureOf(b.name), b.name).toEqual({ src: expect.stringContaining('.png'), width: expect.any(Number), height: expect.any(Number) })
    // Signs that are left over would be on the screen
    for (const text of textsOf(b)) expect(plain(text.replace(/`[^`]+`/g, 'x')), text).not.toMatch(/\*\*|`|\]\(|<|^ /)
  }
})

it('has the target of every link', () => {
  for (const text of [DEVELOPER.intro, ...all.flatMap(textsOf)]) for (const [, to] of text.matchAll(/\]\(([^)]+)\)/g)) {
    if (to!.startsWith('#')) expect(sections.map((s) => s.id)).toContain(to!.slice(1))
    else expect(outside(to!)).toMatch(/^(https:\/\/|#\/manual$)/)
  }
  expect(outside('../../README.md#backup')).toMatch(/^https:\/\/github\.com\/[^.]+\/blob\/main\/README\.md#backup$/)
  expect(outside('../manual/manual.md')).toBe('#/manual')
})

it('links the names of files, and nothing else', () => {
  expect(fileOf('backend/app/main.py')).toMatch(/\/blob\/main\/backend\/app\/main\.py$/)
  expect(fileOf('backend/app/api')).toMatch(/\/tree\/main\/backend\/app\/api$/)
  expect(fileOf('.env.example')).toMatch(/\/blob\/main\/\.env\.example$/)
  for (const x of ['backend', '/api/docs', 'processed/<id>', 'backend/data', 'npm test']) expect(fileOf(x)).toBeUndefined()
})

it('finds what somebody wants to add', () => {
  expect(findSections(sections, 'endpoint')[0]!.id).toBe('an-endpoint')
  expect(findSections(sections, 'alembic revision').map((s) => s.id)).toEqual(['a-table-or-a-column'])
})
