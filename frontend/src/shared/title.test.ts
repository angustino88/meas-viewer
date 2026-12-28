import { expect, it } from 'vitest'
import html from '../../index.html?raw'
import { titleOf } from './title'

it('says the name of the tool, then what is on the page, and leaves out what is not there', () => {
  expect(titleOf('Winter tests', 'My recordings')).toBe('Meadas: Winter tests · My recordings')
  expect(titleOf(undefined, 'My recordings')).toBe('Meadas: My recordings')
})

it('says what the tool is when there is nothing more exact, as the page does before it has loaded', () => {
  expect(titleOf(null, false, '')).toBe('Meadas: Measurement Data Analysis System')
  expect(html).toContain(`<title>${titleOf()}</title>`)
})
