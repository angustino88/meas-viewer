import { expect, it } from 'vitest'
import { TOPICS } from '../guide/topics'
import { pictureOf, SECTIONS } from './content'
import { type Block, findSections, plain, readManual } from './manual'

const inside = (blocks: Block[]): Block[] => blocks.flatMap((b) => ('blocks' in b ? inside(b.blocks) : [b]))
const all = inside(SECTIONS.flatMap((s) => s.blocks))
const textsOf = (b: Block) => ('text' in b ? [b.text] : 'items' in b ? b.items : 'rows' in b ? [b.head, ...b.rows].flat() : 'caption' in b ? [b.caption] : [])

it('reads each kind of block', () => {
  const [one, two] = readManual('---\ntitle: X\n---\n\n# One {#one}\n\nA **b**\nand `c`.\n\n1. First\n2. Second\n\n::: tip\n- x\n:::\n\n![A picture](one.png)\n\n## Two {#two}\n\n| A | B |\n|---|---|\n| `x|y` | |\n\n**Why?**\n: Because.\n')
  expect(one).toMatchObject({ id: 'one', number: '1', chapter: 'one', title: 'One' })
  expect(one!.blocks).toEqual([
    { type: 'text', text: 'A **b** and `c`.' },
    { type: 'steps', items: ['First', 'Second'] },
    { type: 'tip', blocks: [{ type: 'list', items: ['x'] }] },
    { type: 'picture', name: 'one', caption: 'A picture', number: 1 },
  ])
  expect(two).toMatchObject({ number: '1.1', chapter: 'one' })
  expect(two!.blocks).toEqual([
    { type: 'table', head: ['A', 'B'], rows: [['`x|y`', '']] },
    { type: 'question', text: '**Why?**' },
    { type: 'answer', text: 'Because.' },
  ])
})

it('does not leave out what it cannot show', () => {
  expect(() => readManual('# One {#one}\n\n    code\n')).toThrow('cannot show')
  expect(() => readManual('# One\n\nText\n')).toThrow('heading')
})

it('shows the whole manual', () => {
  expect(SECTIONS.filter((s) => s.id === s.chapter).length).toBeGreaterThan(10)
  expect(new Set(SECTIONS.map((s) => s.id)).size).toBe(SECTIONS.length)
  for (const b of all) if (b.type === 'table') for (const row of b.rows) expect(row, row.join(' | ')).toHaveLength(b.head.length)
  // Signs that are left over would be on the screen. Formulas in ` ` may have them.
  for (const text of all.flatMap(textsOf)) expect(plain(text.replace(/`[^`]+`/g, '')), text).not.toMatch(/\*\*|`|\]\(|\{[#.]|:::/)
})

it('has every picture and the target of every link', () => {
  for (const b of all) if (b.type === 'picture') expect(pictureOf(b.name), `Run "npm run web -- ${b.name}" in docs/manual`).toEqual({ src: expect.stringContaining('.webp'), width: expect.any(Number), height: expect.any(Number) })
  const ids = SECTIONS.map((s) => s.id)
  for (const text of all.flatMap(textsOf)) for (const [, id] of text.matchAll(/\]\(#([\w-]+)\)/g)) expect(ids).toContain(id)
  for (const topic of TOPICS) expect(ids).toContain(topic.manual)
})

it('finds sections by all words, titles first', () => {
  expect(findSections(SECTIONS, 'share workspace')[0]!.id).toBe('share')
  expect(findSections(SECTIONS, 'CRC names').map((s) => s.id)).toContain('counters')
  expect(findSections(SECTIONS, 'xylophone share')).toEqual([])
  expect(findSections(SECTIONS, ' ')).toEqual([])
})
