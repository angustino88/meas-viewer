import { beforeEach, expect, it } from 'vitest'
import type { SeriesData } from '../../api/types'
import { drawn } from '../workspace/data'
import { run } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { axisBase, axisNumber, commonBase, longestNumber, numbersIn, setBase } from './numbers'

const state = useWorkspace.getState
const formats = () => ['a', 'b', 'c'].map((id) => state().signals[id]!.style.format)
const style = (format: 'auto' | '2' | 'hex' | 'bin') => ({ style: { format } })

beforeEach(() => {
  state().reset()
  state().setDuration(2000)
  state().addMany(['a', 'b', 'c'].map((id) => ({ signal: { id, name: id, unit: '' } as never, group: { id: 'g', name: 'G' } as never })))
  state().setStyle(['a', 'b', 'c'], { format: 'auto' })
  state().select(null)
  drawn.clear()
})

it('changes the selected signals, or all when none is selected', () => {
  setBase(state(), 'hex')
  expect(formats()).toEqual(['hex', 'hex', 'hex'])
  state().select('b')
  setBase(state(), 'bin')
  expect(formats()).toEqual(['hex', 'bin', 'hex'])
  expect(commonBase(state())).toBe('bin')
  state().select(null)
  expect(commonBase(state())).toBeNull()
})

it('goes from one to the next with the key, and keeps the decimals', () => {
  state().setStyle(['a'], { format: '2' })
  const seen = [1, 2, 3].map(() => { run('base'); return formats().join(' ') })
  expect(seen).toEqual(['hex hex hex', 'bin bin bin', 'auto auto auto'])
  state().setStyle(['a'], { format: '2' })
  state().setStyle(['b'], { format: 'hex' })
  setBase(state(), 'dec')
  expect(formats()).toEqual(['2', 'auto', 'auto'])
})

it('writes an axis in hexadecimal numbers only when all of its values are whole', () => {
  const [whole, parts] = [{ values: [1, null, -300] }, { values: [1, 2.5] }]
  expect(numbersIn(whole)).toEqual({ whole: true, most: -300 })
  expect(axisBase([style('hex'), style('hex')], [whole, whole])).toBe('hex')
  expect(axisBase([style('hex'), style('bin')], [whole, whole])).toBe('dec')
  expect(axisBase([style('hex')], [parts])).toBe('dec')
  expect(axisBase([style('2')], [whole])).toBe('dec')
  expect(axisBase([], [])).toBe('dec')
})

it('never cuts a binary number on an axis', () => {
  expect(axisNumber(10, 'bin', () => true)).toBe('0b1010')
  expect(axisNumber(65536, 'bin', (text) => text.length < 10)).toBe('0x10000')
})

it('knows the longest number that the legend has to show', () => {
  drawn.set('a', { values: [3, 255] } as SeriesData)
  expect(longestNumber('a', { format: 'bin' }, [7, null])).toBe('0b1111 1111')
  expect(longestNumber('a', { format: 'hex' }, [4096])).toBe('0x1000')
  expect(longestNumber('a', { format: 'auto' }, [4096])).toBe('')
})
