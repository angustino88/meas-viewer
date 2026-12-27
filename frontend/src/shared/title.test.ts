import { expect, it } from 'vitest'
import { titleOf } from './title'

it('says first what is on the page, and leaves out what is not there', () => {
  expect(titleOf('Winter tests', 'My recordings')).toBe('Winter tests · My recordings · Meadas')
  expect(titleOf(undefined, 'My recordings')).toBe('My recordings · Meadas')
  expect(titleOf(null, false, '')).toBe('Meadas')
})
