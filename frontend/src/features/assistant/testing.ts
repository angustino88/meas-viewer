import { create } from 'zustand'
import { ApiError, api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { StandardTest, StandardTestRow, Verdict } from '../../api/types'

/** Tests of the assistant with standard questions. This page asks for each step, also when the window with the results is closed. */
export const VERDICTS: Record<Verdict, string> = { right: 'Correct', named: 'Among the causes', wrong: 'Not found', none: 'Skipped' }
/** Better verdicts are higher. */
const RANK: Record<Verdict, number> = { right: 2, named: 1, wrong: 0, none: 0 }

export const testKey = (space: string, id: string) => ['standard', space, id]
export const listKey = (space: string) => ['standard', space, 'list']

export const answered = (x: StandardTestRow) => Object.values(x.verdicts).reduce((a, b) => a + b, 0)
/** Of the questions that had an answer. A skipped one says nothing about the assistant. */
export function scoreOf(x: StandardTestRow): string {
  const { right, named, wrong } = x.verdicts, all = right + named + wrong
  return all ? `${right} of ${all} correct (${Math.round((100 * right) / all)} %)` : 'No answer yet'
}
/** What has changed since the test before. */
export function changeOf(now: Verdict | null, before: Verdict | null): 'better' | 'worse' | null {
  if (!now || !before || now === 'none' || RANK[now] === RANK[before]) return null
  return RANK[now] > RANK[before] ? 'better' : 'worse'
}

interface Testing { id: string | null; lost: string | null } // the test that runs in this page, and why the server did not answer
export const useTesting = create<Testing>()(() => ({ id: null, lost: null }))

const SOON = 1500 // ms, while signals are read or the AI is busy
const LATER = 10_000 // after an error of the connection
let turn = 0

export async function runTest(space: string, id: string) {
  const mine = ++turn // another start or a stop ends this one
  const sleep = (ms: number) => new Promise((done) => setTimeout(done, ms))
  useTesting.setState({ id, lost: null })
  while (mine === turn) {
    try {
      const { wait, ...now } = await api.nextOfTest(space, id)
      keepTest(space, now)
      if (mine !== turn) return
      useTesting.setState({ lost: null })
      if (now.problem || now.answers.every((a) => a.verdict)) break
      if (wait) await sleep(SOON)
    } catch (error) {
      if (mine !== turn) return
      useTesting.setState({ lost: (error as Error).message })
      // It was deleted, or the access is gone: asking again would not help.
      if (error instanceof ApiError && error.status >= 400 && error.status < 500) return useTesting.setState({ id: null })
      await sleep(LATER)
    }
  }
  if (mine === turn) stopTest()
}
export function stopTest() {
  turn++
  useTesting.setState({ id: null, lost: null })
}
export function keepTest(space: string, now: StandardTest) {
  queryClient.setQueryData(testKey(space, now.id), now)
  void queryClient.invalidateQueries({ queryKey: listKey(space) })
}
