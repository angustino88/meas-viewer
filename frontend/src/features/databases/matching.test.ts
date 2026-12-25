import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { DatabaseMessageHead, MessageDifference } from '../../api/types'
import { keyOf } from './compare'
import { countPairs, flipped, join, newlyAlone, NO_PAIRS, savedPairs, savePairs, separate } from './matching'

describe('pairs of messages by hand', () => {
  it('has each message only once', () => {
    let pairs = join(NO_PAIRS, [3, 5])
    pairs = join(pairs, [8, 9])
    expect(pairs).toEqual({ joined: '3-5.8-9', apart: '' })
    expect(join(pairs, [3, 9]).joined).toBe('3-9')
    expect(countPairs(pairs)).toBe(2)
  })

  it('takes back what was done before', () => {
    const apart = separate(join(NO_PAIRS, [3, 5]), [3, 5])
    expect(apart).toEqual({ joined: '', apart: '3-5' })
    expect(separate(apart, [3, 5])).toEqual(apart)
    expect(join(apart, [3, 5])).toEqual({ joined: '3-5', apart: '' })
    expect(join(apart, [3, 6])).toEqual({ joined: '3-6', apart: '3-5' })
    expect(flipped({ joined: '3-5.8-9', apart: '1-2' })).toEqual({ joined: '5-3.9-8', apart: '2-1' })
  })

  it('says which other messages have lost their partner', () => {
    const head = (name: string, number: number): DatabaseMessageHead => ({ name, number, id: number, extended: false, containers: [] })
    const only = (before: DatabaseMessageHead | null, after: DatabaseMessageHead | null) => ({ status: before ? 'removed' : 'added', before, after }) as MessageDifference
    const gone = only(head('Next', 3), null), right = only(head('Right', 1), null), other = only(null, head('Right', 1))
    const step = { from: NO_PAIRS, to: NO_PAIRS, alone: new Set([keyOf(gone)]), key: '', reviewed: false, chosen: null }
    // Next takes the partner of Right.
    expect(newlyAlone([right, { status: 'changed', before: head('Next', 3), after: head('Right', 1) } as MessageDifference], { ...step, joined: true, before: head('Next', 3), after: head('Right', 1) })).toEqual([right])
    // The two that were separated are alone on purpose, and Next was before.
    expect(newlyAlone([gone, right, other], { ...step, joined: false, before: head('Right', 1), after: head('Right', 1) })).toEqual([])
  })

  describe('in this browser', () => {
    const a = { id: 'a', cluster: '' }, b = { id: 'b', cluster: 'Body' }
    const store = new Map<string, string>()
    beforeEach(() => { store.clear(); vi.stubGlobal('localStorage', { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v) }) })

    it('is remembered in both directions, and only once', () => {
      savePairs(a, b, { joined: '3-5', apart: '' })
      expect(savedPairs(b, a)).toEqual({ joined: '5-3', apart: '' })
      savePairs(b, a, { joined: '', apart: '1-2' })
      expect(savedPairs(a, b)).toEqual({ joined: '', apart: '2-1' })
      savePairs(a, b, NO_PAIRS)
      expect(savedPairs(b, a)).toEqual(NO_PAIRS)
    })

    it('ignores what is damaged', () => {
      for (const text of ['{', '3', '[["x"]]']) { store.set('databases-pairs', text); expect(savedPairs(a, b)).toEqual(NO_PAIRS) }
    })
  })
})
