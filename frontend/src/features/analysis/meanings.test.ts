import { expect, it } from 'vitest'
import type { MeaningOfNumber, Meanings } from '../../api/types'
import { unknownOf, withoutChoice } from './meanings'

const one = (more: Partial<MeaningOfNumber>): MeaningOfNumber => ({ number: '1', here: true, text: '', means: '', own: '', alone: '', ...more })
const all = (numbers: MeaningOfNumber[], more: Partial<Meanings> = {}): Meanings => ({ status: 'ready', choices: [], understood: true, state: true, free: false, scaled: false, many: false, unit: '', unit_problem: '', unit_usual: '', numbers, reverse: null, ...more })

it('says how a number is read when nobody chose a meaning', () => {
  const used = all([])
  expect(withoutChoice(one({ text: 'Gear_Rear', means: 'reverse' }), used)).toBe('Reverse (text)')
  expect(withoutChoice(one({ alone: 'pressed' }), used)).toBe('Pressed (number)')
  expect(withoutChoice(one({ alone: 'not reverse' }), used)).toBe('Not reverse')
  expect(withoutChoice(one({ text: 'Stufe_A' }), used)).toBe('Not known')
  expect(withoutChoice(one({ text: 'Zone 2' }), all([], { understood: false }))).toBe('As it is written')
  expect(withoutChoice(one({ text: 'Max' }), all([], { state: false }))).toBe('A measured value')
})

it('counts only what is in the recording and not known', () => {
  const numbers = [one({}), one({ here: false }), one({ own: 'car' }), one({ means: 'truck' }), one({ alone: 'yes' })]
  expect(unknownOf(all(numbers))).toHaveLength(1)
  expect(unknownOf(all(numbers, { understood: false }))).toHaveLength(0)
})
