import { expect, test } from 'vitest'
import { fitText } from './fit'

test('what is not known is said, and never as the same', () => {
  const reason = (about: string, says: 'same' | 'partly' | 'other' | 'unknown') => ({ about, says, text: '' })
  expect(fitText([reason('Vehicle', 'same'), reason('Control unit', 'unknown'), reason('Version', 'other'), reason('Signals', 'partly'), reason('Trouble codes', 'unknown')]))
    .toBe('The same: vehicle. Partly the same: signals. Different: version. Not known: control unit, trouble codes.')
  expect(fitText([])).toBe('')
})
