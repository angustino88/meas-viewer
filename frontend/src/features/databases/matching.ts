import type { DatabaseBus, DatabaseMessageHead, MessageDifference, PairsByHand } from '../../api/types'
import { keyOf } from './compare'

/** Which messages belong together, when somebody knows it better than the tool. The text is used in addresses too. */
type Pair = readonly [before: number, after: number]

export const NO_PAIRS: PairsByHand = { joined: '', apart: '' }

const read = (text: string): Pair[] => (text ? text.split('.') : []).flatMap((x) => { const found = /^(\d+)-(\d+)$/.exec(x); return found ? [[Number(found[1]), Number(found[2])] as const] : [] })
const write = (pairs: Pair[]) => pairs.map((p) => p.join('-')).join('.')
const same = (a: Pair, b: Pair) => a[0] === b[0] && a[1] === b[1]

/** Neither of the two stays with another message. */
export const join = ({ joined, apart }: PairsByHand, pair: Pair): PairsByHand => ({
  joined: write([...read(joined).filter((p) => p[0] !== pair[0] && p[1] !== pair[1]), pair]),
  apart: write(read(apart).filter((p) => !same(p, pair))),
})
export const separate = ({ joined, apart }: PairsByHand, pair: Pair): PairsByHand => ({
  joined: write(read(joined).filter((p) => !same(p, pair))),
  apart: write([...read(apart).filter((p) => !same(p, pair)), pair]),
})
const flip = (text: string) => write(read(text).map(([a, b]) => [b, a] as const))
/** For the same two files the other way round. */
export const flipped = ({ joined, apart }: PairsByHand): PairsByHand => ({ joined: flip(joined), apart: flip(apart) })
export const countPairs = ({ joined, apart }: PairsByHand) => read(joined).length + read(apart).length

/** What was done last, to say what came of it, and to take it back. */
export interface Step {
  from: PairsByHand
  to: PairsByHand
  joined: boolean // or separated
  before: DatabaseMessageHead
  after: DatabaseMessageHead
  alone: ReadonlySet<string> // what only one file had before
  key: string
  reviewed: boolean
  chosen: string | null
}
export const isAlone = (d: MessageDifference) => d.status !== 'changed'
/** Messages that have lost their partner by this step. The two that were separated are meant to be alone. */
export const newlyAlone = (differences: MessageDifference[], { alone, joined, before, after }: Step) =>
  differences.filter((d) => isAlone(d) && !alone.has(keyOf(d)) && (joined || (d.before?.number !== before.number && d.after?.number !== after.number)))

// This browser remembers them, for the next time that the two files are compared.

const KEY = 'databases-pairs'
const MOST = 40 // comparisons
type Saved = [comparison: string, joined: string, apart: string][]

const nameOf = (a: DatabaseBus, b: DatabaseBus) => [a, b].map((x) => `${x.id}/${x.cluster}`).join(' ')

function readSaved(): Saved {
  try {
    const found: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(found) ? found.filter((x): x is Saved[number] => Array.isArray(x) && x.length === 3 && x.every((y) => typeof y === 'string')) : []
  } catch { return [] /* storage not available, or damaged */ }
}

export function savedPairs(first: DatabaseBus, second: DatabaseBus): PairsByHand {
  const saved = readSaved()
  const find = (name: string) => { const x = saved.find(([n]) => n === name); return x && { joined: x[1], apart: x[2] } }
  const other = find(nameOf(second, first))
  return find(nameOf(first, second)) ?? (other ? flipped(other) : NO_PAIRS)
}

export function savePairs(first: DatabaseBus, second: DatabaseBus, pairs: PairsByHand) {
  const names = [nameOf(first, second), nameOf(second, first)]
  const rest = readSaved().filter(([n]) => !names.includes(n))
  try { localStorage.setItem(KEY, JSON.stringify([...(countPairs(pairs) ? [[names[0], pairs.joined, pairs.apart]] : []), ...rest].slice(0, MOST))) } catch { /* storage full or not available */ }
}
