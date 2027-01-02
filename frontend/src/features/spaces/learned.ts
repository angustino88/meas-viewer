import type { Learned, LearnedSignal } from '../../api/types'
import { csvText } from '../analysis/busTable'
import { labelOf } from '../analysis/ai'
import { readTable } from '../analysis/vehicleMap'

/** What people have confirmed about signals: as a list, and as a file for Excel. */

export const meaningOf = (x: LearnedSignal) => (x.kind === 'input' ? labelOf(x.meaning) : x.meaning)

export function filterLearned(rows: Learned[], text: string): Learned[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  return words.length ? rows.filter((x) => { const all = [meaningOf(x), x.meaning, x.meaning_group, x.name, x.group, x.unit].join(' ').toLowerCase(); return words.every((w) => all.includes(w)) }) : rows
}

const people = (n: number) => `${n} ${n === 1 ? 'person' : 'people'}`
export const saidBy = ({ right, wrong }: Learned) => [right && `correct: ${people(right)}`, wrong && `incorrect: ${people(wrong)}`].filter(Boolean).join(', ')

const HEAD = ['kind', 'meaning', 'meaning_message', 'meaning_unit', 'signal', 'message', 'channel', 'unit', 'answer', 'details', 'people_right', 'people_wrong']
/** A spreadsheet would run a name that begins like a formula. */
const safe = (text: string) => (/^[=+\-@\t\r']/.test(text) ? `'${text}` : text)
const plain = (text: string) => (/^'[=+\-@\t\r']/.test(text) ? text.slice(1) : text)

export const learnedCsv = (rows: Learned[]) => csvText([HEAD, ...rows.map((x) => [
  x.kind, ...[x.meaning, x.meaning_group, x.meaning_unit, x.name, x.group, x.source, x.unit].map(safe),
  x.right > x.wrong ? 'right' : x.right < x.wrong ? 'wrong' : 'unclear', Object.keys(x.details).length ? JSON.stringify(x.details) : '', x.right, x.wrong,
])])

export type LearnedRow = LearnedSignal & { right: boolean }
/** Rows on which people did not agree are left out. */
export function readLearned(text: string): LearnedRow[] {
  const [head = [], ...rows] = readTable(text.replace(/^\uFEFF/, ''))
  const at = Object.fromEntries(head.map((x, i) => [x.toLowerCase(), i]))
  if (!('meaning' in at && 'signal' in at)) throw new Error('This is not a list of learned signals. It needs a first row with the columns “meaning” and “signal”. “Save as CSV” gives you a file to start with.')
  const found = rows.flatMap((cells, i): LearnedRow[] => {
    const cell = (name: string) => plain(cells[at[name] ?? -1] ?? '')
    const [answer, name, meaning] = [cell('answer').toLowerCase() || 'right', cell('signal'), cell('meaning')]
    if ((!name && !meaning) || answer === 'unclear') return []
    const line = `Line ${i + 2}`
    if (!name || !meaning) throw new Error(`${line} needs a meaning and a signal.`)
    if (answer !== 'right' && answer !== 'wrong') throw new Error(`${line}: the answer has to be right or wrong.`)
    const kind = cell('kind').toLowerCase() || 'input'
    if (kind !== 'input' && kind !== 'same') throw new Error(`${line}: the kind has to be input or same.`)
    let details: LearnedSignal['details'] = {}
    try { details = JSON.parse(cell('details') || '{}') } catch { throw new Error(`${line}: the details cannot be read.`) }
    return [{ kind, meaning, meaning_group: cell('meaning_message'), meaning_unit: cell('meaning_unit'), name, group: cell('message'), source: cell('channel'), unit: cell('unit'), right: answer === 'right', details }]
  })
  if (!found.length) throw new Error('This file has no signals.')
  return found
}
