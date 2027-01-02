import { expect, it } from 'vitest'
import type { PartState, ServerPart } from '../../api/types'
import { sortParts, summary } from './server'

const part = (name: string, state: PartState): ServerPart => ({ part: name, state, text: '', at: null, since: null })

it('says in one sentence how the server is', () => {
  const text = (...states: PartState[]) => summary(states.map((x) => part('disk', x))).text
  expect(text('good', 'off')).toBe('The server works.') // without a backup or an AI, nothing is broken
  expect(text('good', 'warning')).toBe('The server works, but one part needs a look.')
  expect(text('warning', 'warning')).toBe('The server works, but 2 parts need a look.')
  expect(text('bad', 'warning')).toBe('One part of the server does not work.')
  expect(text('bad', 'bad')).toBe('2 parts of the server do not work.')
})

it('shows first what needs a look', () => {
  const parts = [part('heavy', 'good'), part('disk', 'warning'), part('redis', 'good'), part('backup', 'bad'), part('assistant', 'off')]
  expect(sortParts(parts).map((x) => x.part)).toEqual(['backup', 'disk', 'assistant', 'heavy', 'redis'])
})
