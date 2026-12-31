import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../../api/client'
import type { KnowledgeEntry, Skill } from '../../api/types'
import { useLayout } from '../workspace/shortcuts'
import { resetAssistant, useAssistant } from './assistant'
import { blocksOf, choosable, importSkills, lettersOf, partsOfText, skillsWith, trySkill, usageOf, withStep } from './skills'

const skill = (id: string, more: Partial<Skill> = {}): Skill => ({
  id, title: id, builtin: false, area: 'recording', state: 'on', replaces: null, tags: [], domain: null,
  texts: { when: '', needs: '', steps: '', decide: '', avoid: '' }, by: null, updated_at: null, answers: 0, solved: 0, named: 0, ...more,
})

afterEach(() => { vi.restoreAllMocks(); resetAssistant() })

describe('which skill a question can use', () => {
  const all = [skill('own'), skill('draft', { state: 'draft' }), skill('off', { state: 'off' }), skill('old', { state: 'outdated' }), skill('replaced', { state: 'replaced' }), skill('code', { area: 'code' })]
  const ids = (code: boolean) => choosable(all, code).map((x) => [x.area, ...x.some.map((y) => y.id)])

  it('offers what is in use, and drafts, but nothing else', () => {
    expect(ids(false)).toEqual([['recording', 'own', 'draft']])
  })
  it('offers those for source code only with source code', () => {
    expect(ids(true)).toEqual([['recording', 'own', 'draft'], ['code', 'code']])
    expect(choosable([skill('off', { state: 'off' })], true)).toEqual([])
  })
})

describe('the search in all skills', () => {
  const all = [
    skill('Who brakes', { texts: { when: 'The car slows down', needs: '', steps: 'Look at ESP', decide: '', avoid: '' }, domain: 'Chassis', by: 'Ann Example', tags: ['Model A'], state: 'draft' }),
    skill('Bus faults', { builtin: true }),
  ]
  const ids = (...x: Parameters<typeof skillsWith> extends [unknown, ...infer R] ? R : never) => skillsWith(all, ...x).map((s) => s.id)

  it('needs all words, in any order and in all that the list shows', () => {
    expect(ids('', 'all')).toEqual(['Who brakes', 'Bus faults'])
    expect(ids(' SLOWS  who ', 'all')).toEqual(['Who brakes'])
    for (const text of ['chassis', 'ann', 'model a', 'draft']) expect(ids(text, 'all')).toEqual(['Who brakes'])
    expect(ids('ESP', 'all')).toEqual([]) // nobody would see why it is there
  })
  it('shows only own ones, or only those of Meadas', () => {
    expect(ids('', 'own')).toEqual(['Who brakes'])
    expect(ids('', 'builtin')).toEqual(['Bus faults'])
    expect(ids('who', 'builtin')).toEqual([])
  })
})

describe('the lists in a text', () => {
  it('keeps the numbers that somebody has written', () => {
    expect(blocksOf('First:\n1. a\n2) b\n\n4. c\n- d')).toEqual([
      { kind: 'text', text: 'First:' }, { kind: 'steps', items: [{ number: 1, text: 'a' }, { number: 2, text: 'b' }, { number: 4, text: 'c' }] }, { kind: 'points', items: [{ text: 'd' }] },
    ])
  })
  it('leaves what belongs to a step there', () => {
    expect(blocksOf('  1. a\n  2. b')).toEqual([{ kind: 'steps', items: [{ number: 1, text: 'a' }, { number: 2, text: 'b' }] }])
    expect(blocksOf('1. a\n   - b\nc\n\n   d\n\ne\nf')).toEqual([{ kind: 'steps', items: [{ number: 1, text: 'a\n- b\nc\nd' }] }, { kind: 'text', text: 'e\nf' }])
  })
  it('does not take a value or a bold word for a list', () => {
    expect(blocksOf('1.5 V is low\n-3 m/s² is hard\n**Statistics** first')).toEqual([{ kind: 'text', text: '1.5 V is low\n-3 m/s² is hard\n**Statistics** first' }])
    expect(blocksOf('')).toEqual([])
  })
})

describe('whether a skill has helped', () => {
  const told = (answers: number, solved = 0, named = 0) => usageOf({ answers, solved, named })
  it('says it in words', () => {
    expect(told(0)).toBe('No answer has used it yet.')
    expect(told(1)).toBe('1 answer has used it. Nobody has said yet what it was.')
    expect(told(5, 3, 2)).toBe('5 answers have used it. People have said what it was for 3 of them. The assistant had named the cause in 2.')
  })
})

describe('the name of a step in a text', () => {
  const put = (text: string) => { const x = withStep(text.replace('|', ''), text.indexOf('|'), 'Bus health'); return `${x.text.slice(0, x.at)}|${x.text.slice(x.at)}` }
  it('is bold, with a space where one is needed', () => {
    expect(put('|')).toBe('**Bus health**|')
    expect(put('1. |')).toBe('1. **Bus health**|')
    expect(put('Use|for')).toBe('Use **Bus health** |for')
    expect(put('Use |, then')).toBe('Use **Bus health**|, then')
    expect(put('a\n|\nb')).toBe('a\n**Bus health**|\nb')
  })
})

it('finds what is bold and what is code, and leaves the rest as it is', () => {
  expect(partsOfText('1. **Bus health** and `#if` 2 ** 3 **')).toEqual([
    { kind: 'text', text: '1. ' }, { kind: 'bold', text: 'Bus health' }, { kind: 'text', text: ' and ' }, { kind: 'code', text: '#if' }, { kind: 'text', text: ' 2 ** 3 **' },
  ])
  expect(partsOfText('')).toEqual([])
})

it('counts the letters as the server does', () => {
  expect(lettersOf({ when: ' ab ', steps: 'c\nd' })).toBe(5)
})

it('takes a skill for the next question, and forgets it with the recording', () => {
  useAssistant.setState({ shown: 'answer' })
  trySkill('own')
  expect(useAssistant.getState()).toMatchObject({ shown: null, skill: 'own' })
  expect(useLayout.getState().bottom).toBe('assistant')
  resetAssistant()
  expect(useAssistant.getState().skill).toBeNull()
})

it('imports the other files when one cannot be read', async () => {
  vi.spyOn(api, 'addSkill').mockImplementation(async (_space, file) => {
    if (file.name === 'bad.md') throw new Error('This is no file of a skill.')
    return { id: file.name } as KnowledgeEntry
  })
  const { added, failed } = await importSkills('w', ['a.md', 'bad.md', 'b.md'].map((x) => new File(['x'], x)))
  expect(added.map((x) => x.id)).toEqual(['a.md', 'b.md'])
  expect(failed).toEqual(['bad.md: This is no file of a skill.'])
})
