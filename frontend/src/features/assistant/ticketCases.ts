import { create } from 'zustand'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { FixPart, LeftOut, TicketCases } from '../../api/types'
import { formatCount } from '../../shared/format'

/** The browser asks for one problem after the other, so that whoever closes the page spends no more tokens. It goes on when only the window is closed. */
export interface Finding { entry: string; most: number; read: number; found: number; running: boolean; error: string | null }
export const useFinding = create<{ now: Finding | null }>()(() => ({ now: null }))
const change = (to: (x: Finding) => Partial<Finding>) => useFinding.setState(({ now }) => ({ now: now && { ...now, ...to(now) } }))

let turn = 0 // so that one that was stopped does not go on with the next one

export async function findCases(entry: string, most: number, code: boolean) {
  if (useFinding.getState().now?.running) return
  const mine = ++turn
  const goesOn = () => mine === turn && !!useFinding.getState().now?.running
  useFinding.setState({ now: { entry, most, read: 0, found: 0, running: true, error: null } })
  try {
    for (let n = 0; n < most && goesOn(); n++) {
      const x = await api.findCase(entry, code)
      if (!x) break
      if (mine === turn) change((now) => ({ read: now.read + 1, found: now.found + (x.state === 'proposed' ? 1 : 0) }))
      void queryClient.invalidateQueries({ queryKey: ['ticket-cases', entry] })
    }
  } catch (error) {
    if (mine === turn) change(() => ({ error: error instanceof Error ? error.message : String(error) }))
  }
  if (mine === turn) change(() => ({ running: false }))
  void queryClient.invalidateQueries({ queryKey: ['ticket-cases', entry] })
}
/** The question that was sent is still answered. */
export const stopFinding = () => change(() => ({ running: false }))

const WHY: Record<LeftOut, string> = {
  open: 'not solved', refused: 'closed without a fix, such as duplicates', no_problem: 'wishes and plans', short: 'with hardly any text', known: 'read or decided before',
}
/** What the rules have left out, the most frequent reason first */
export const leftOut = (x: TicketCases) =>
  (Object.entries(x.left_out) as [LeftOut, number][]).sort((a, b) => b[1] - a[1]).map(([why, n]) => `${formatCount(n)} ${WHY[why]}`).join(', ')

/** The parts of one file together. The server has cut them for the search. */
export function ofFiles(parts: FixPart[]): FixPart[] {
  const found: FixPart[] = []
  for (const x of parts) {
    const last = found.at(-1)
    if (last && last.name === x.name && last.path === x.path) last.text += `\n${x.text}`
    else found.push({ ...x })
  }
  return found
}
