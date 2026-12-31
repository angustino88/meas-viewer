import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../api/client'
import type { TicketCase } from '../../api/types'
import { findCases, leftOut, ofFiles, stopFinding, useFinding } from './ticketCases'

const one = (state: TicketCase['state']) => ({ state }) as TicketCase
afterEach(() => { vi.restoreAllMocks(); useFinding.setState({ now: null }) })

it('asks for one problem after the other, until there is no more', async () => {
  const ask = vi.spyOn(api, 'findCase').mockResolvedValueOnce(one('proposed')).mockResolvedValueOnce(one('nothing')).mockResolvedValue(null)
  await findCases('a', 10, false)
  expect(ask).toHaveBeenCalledTimes(3)
  expect(useFinding.getState().now).toMatchObject({ read: 2, found: 1, running: false, error: null })
})

it('asks for no more than somebody wants, and stops', async () => {
  const ask = vi.spyOn(api, 'findCase').mockResolvedValue(one('proposed'))
  await findCases('a', 2, true)
  expect(ask).toHaveBeenCalledTimes(2)
  expect(ask).toHaveBeenCalledWith('a', true)
  ask.mockImplementation(() => { stopFinding(); return Promise.resolve(one('proposed')) })
  await findCases('a', 50, true)
  expect(ask).toHaveBeenCalledTimes(3)
})

it('ends with a problem, and does not spend more tokens', async () => {
  const ask = vi.spyOn(api, 'findCase').mockRejectedValue(new Error('The AI cannot be reached.'))
  await findCases('a', 10, false)
  expect(ask).toHaveBeenCalledTimes(1)
  expect(useFinding.getState().now).toMatchObject({ running: false, error: 'The AI cannot be reached.' })
})

it('says why tickets were left out', () => {
  expect(leftOut({ tickets: 9, left_out: { short: 1, open: 1200 }, code: false, problems: 1, waiting: 1, nothing: 0, groups: [] })).toBe('1,200 not solved, 1 with hardly any text')
})

it('puts the parts of a file together', () => {
  const part = (path: string, text: string, name = 'radar #12') => ({ name, path, text })
  const parts = [part('', 'Why'), part('a.c', '-1'), part('a.c', '+2'), part('b.c', '+3'), part('b.c', '+4', 'radar #13')]
  expect(ofFiles(parts)).toEqual([part('', 'Why'), part('a.c', '-1\n+2'), part('b.c', '+3'), part('b.c', '+4', 'radar #13')])
  expect(parts[1]!.text).toBe('-1') // the answer of the server stays as it is
})
