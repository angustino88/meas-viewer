import { describe, expect, it } from 'vitest'
import type { GraphLink } from '../../api/types'
import { MOST_LINES, placed, ROW, shortened, width } from './connections'

const link = (kind: string, key: string, weight = 1): GraphLink => ({ kind, key, name: key, count: 1, trust: 'written', weight, relation: 'is seen in' })

describe('the picture of the connections', () => {
  it('has what is seen on the left, and what it means on the right', () => {
    const { points, height, hidden } = placed([link('cause', 'a'), link('cause', 'b'), link('signal', 's'), link('fix', 'f')])
    expect(points.map((x) => [x.key, x.side])).toEqual([['s', 'left'], ['a', 'right'], ['b', 'right'], ['f', 'right']])
    expect(height).toBe(3 * ROW)
    expect(points[0]!.y).toBe(1.5 * ROW) // one alone is in the middle
    expect(hidden).toBe(0)
  })
  it('leaves out the weakest ones, and says how many', () => {
    const { points, hidden } = placed(Array.from({ length: MOST_LINES + 2 }, (_, i) => link('signal', `s${i}`, i)))
    expect(points.map((x) => x.key)).not.toContain('s0')
    expect([points.length, hidden]).toEqual([MOST_LINES, 2])
  })
  it('has thicker lines for stronger connections, and none that is too thin', () => {
    const all = [link('cause', 'a', 10), link('cause', 'b', 0)]
    expect(all.map((x) => width(x, all))).toEqual([5, 1.5])
  })
  it('shortens long names', () => {
    expect(shortened('Bad ground of the BMS', 11)).toBe('Bad ground…')
    expect(shortened('Short', 11)).toBe('Short')
  })
})
