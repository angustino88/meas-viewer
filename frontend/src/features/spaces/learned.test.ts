import { describe, expect, it } from 'vitest'
import type { Learned } from '../../api/types'
import { filterLearned, learnedCsv, meaningOf, readLearned, saidBy } from './learned'

const one = (more: Partial<Learned>): Learned => ({
  key: 'k', kind: 'input', meaning: 'speed', meaning_group: '', meaning_unit: '', name: 'KBI_angez', group: 'FZ_01', source: 'CAN 1', unit: 'km/h',
  details: {}, right: 2, wrong: 0, mine: true, updated_at: '', ...more,
})

describe('the learned signals', () => {
  const rows = [
    one({}), one({ meaning: 'object.{n}.distance_x', name: 'Z{n}_lx', details: { options: { objects_right: true }, adjust: { factor: 2, offset: 0, unit: 'm', values: { 1: 'a,"b"' } } } }),
    one({ kind: 'same', meaning: '=1+1', meaning_group: 'M;1', name: "'x", right: 0, wrong: 1 }), one({ meaning: 'gear', right: 1, wrong: 1 }),
  ]
  it('come back from the file as they were, without those that people do not agree on', () => {
    const text = learnedCsv(rows)
    expect(text).toContain("'=1+1")
    const back = readLearned(text)
    expect(back.map((x) => x.right)).toEqual([true, true, false])
    back.forEach((x, i) => {
      const { key: _k, right: _r, wrong: _w, mine: _m, updated_at: _u, ...same } = rows[i]!
      expect(x).toMatchObject(same)
    })
    expect(readLearned('meaning;signal\nspeed;v\n;\n')).toMatchObject([{ kind: 'input', meaning: 'speed', name: 'v', right: true, details: {} }])
  })
  it.each([
    ['a,b\n1,2', 'This is not a list'], ['meaning,signal\n', 'no signals'], ['meaning,signal\nspeed,', 'Line 2 needs'], ['meaning,signal,answer\nspeed,v,maybe', 'right or wrong'],
    ['meaning,signal,kind\nspeed,v,x', 'input or same'], ['meaning,signal,details\nspeed,v,{', 'cannot be read'],
  ])('says what is wrong with %j', (text, message) => expect(() => readLearned(text)).toThrow(message))
  it('can be searched by what they mean and are called', () => {
    expect(filterLearned(rows, 'other ROAD lx').map((x) => x.name)).toEqual(['Z{n}_lx'])
    expect(filterLearned(rows, ' ')).toHaveLength(4)
    expect(meaningOf(rows[1]!)).toBe('Other road users: Distance ahead')
    expect(saidBy(rows[3]!)).toBe('correct: 1 person, incorrect: 1 person')
  })
})
