import { describe, expect, it } from 'vitest'
import { choiceText, choose, isShown } from './messages'

describe('messages of the trace', () => {
  it('hides the unticked ones', () => {
    const one = choose(null, ['1-100'], false)
    expect(one).toEqual({ hide: true, keys: ['1-100'] })
    expect([isShown(one, '1-100'), isShown(one, '1-200')]).toEqual([false, true])
    expect(choiceText(one)).toBe('1 message hidden')
    expect(choose(one, ['1-100'], true)).toBeNull() // all again
  })

  it('shows only the ticked ones after all were unticked', () => {
    const two = choose({ hide: false, keys: [] }, ['1-100', '1-200', '1-100'], true)
    expect(two).toEqual({ hide: false, keys: ['1-100', '1-200'] })
    expect([isShown(two, '1-200'), isShown(two, '1-300')]).toEqual([true, false])
    expect(choiceText(two)).toBe('2 messages')
    expect(choose(two, ['1-100', '1-200'], false)).toEqual({ hide: false, keys: [] })
  })
})
