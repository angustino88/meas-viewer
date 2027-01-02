import { expect, it } from 'vitest'
import { commandsFor, stateOf, systemOf } from './accessKeys'

const now = Date.parse('2026-03-01T12:00:00Z')

it('says how long a key works, and why it does not', () => {
  const key = (expires_at: string, works = true) => stateOf({ expires_at, works }, now)
  expect(key('2026-06-01T12:00:00Z')).toEqual({ text: 'Until 1 Jun 2026', tone: 'good' })
  expect(key('2026-03-10T12:00:00Z').tone).toBe('soon')
  expect(key('2026-02-20T12:00:00Z', false)).toEqual({ text: 'Expired on 20 Feb 2026', tone: 'bad' })
  expect(key('2026-06-01T12:00:00Z', false)).toMatchObject({ tone: 'bad', text: expect.stringContaining('Does not work') })
})

it('says what to type on each system', () => {
  const address = 'https://meadas.example.com'
  expect(commandsFor('windows', address)).toEqual({ key: '$env:MEADAS_KEY = "<your key>"', upload: `python meadas_upload.py ${address} drive.mf4` })
  expect(commandsFor('linux', address)).toEqual({ key: 'export MEADAS_KEY="<your key>"', upload: `python3 meadas_upload.py ${address} drive.mf4` })
  expect(systemOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)')).toBe('windows')
  expect(systemOf('Mozilla/5.0 (X11; Linux x86_64)')).toBe('linux')
})
