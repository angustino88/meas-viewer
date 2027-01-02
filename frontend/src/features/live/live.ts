import { useEffect } from 'react'
import { queryClient } from '../../api/queryClient'
import type { Group } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { reloadBookmarks } from '../analysis/bookmarks'
import { useBus } from '../analysis/bus'
import { useDiagnostics } from '../analysis/diagnostics'
import { useEvents } from '../analysis/events'
import { stopPlay } from '../analysis/play'
import { useHistogram, useSpectrum, useTable } from '../analysis/values'
import { useVehicle } from '../analysis/vehicle'
import { reloadVideo } from '../analysis/watch'
import { useXy } from '../analysis/xy'
import { useTrace, useTracePlace } from '../trace/state'
import { forgetResults, reloadGroups } from '../workspace/groups'
import { flushSession, keepSession } from '../workspace/session'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { keepsView, nameOf, type Shared, startSession } from './engine'
import { type Look, lookNow, parseLook, showLook, textOf } from './look'
import { pointerNow } from './pointer'
import { liveAddress, useLive } from './state'

/** People look at one recording together: the same signals, time, probes and panels. How that works is in engine.ts. */
export const joinLive = (id: string) => { useLayout.setState({ live: false }); location.hash = liveAddress(id) }

/** Somebody has attached a file or changed a computed signal. */
async function signalsChanged(id: string) {
  await reloadGroups(id)
  for (const kind of ['attachments', 'frames', 'bus', 'names', 'diagnostics', 'diagnostic', 'did-signals']) void queryClient.invalidateQueries({ queryKey: [kind, id] })
  void forgetResults(id)
}

const roomOf = (id: string) => `measurements/${id}` as const
const groupsOf = (id: string) => queryClient.getQueryData<Group[]>(['channels', id]) ?? []

function recording(id: string): Shared<Look> {
  const groups = () => groupsOf(id)
  return {
    room: roomOf(id),
    now: () => lookNow(groups()),
    text: textOf,
    parse: parseLook,
    show: async (look, last, stopped) => {
      const { all } = await showLook(look, last, groups, stopped)
      return all ? null : `${nameOf(useLive.getState().leader) ?? 'A participant'} compares with a recording to which you have no access. Its signals are not shown.`
    },
    begin: () => { stopPlay(); void flushSession() },
    own: (from) => { if (from) keepSession(); else void flushSession() },
    changed: { bookmarks: () => void reloadBookmarks(id), video: () => void reloadVideo(id), signals: () => signalsChanged(id) },
    watch: (changed) => [useWorkspace, useLayout, useTrace, useTracePlace, useEvents, useBus, useDiagnostics, useXy, useHistogram, useSpectrum, useTable, useVehicle].map((store) => store.subscribe(changed)),
    pointer: pointerNow,
    marks: { on: '.graph-stage', name: ({ signal, t }) => [useWorkspace.getState().signals[signal ?? '']?.name ?? 'a place', t !== null && `at ${formatSeconds(t, 3)} s`].filter(Boolean).join(' ') },
  }
}
export const startLive = (id: string) => startSession(recording(id))

/** After leaving, while the recording stays open. */
async function comeBack(id: string, keep: boolean) {
  const { before } = useLive.getState()
  useLive.setState({ before: null })
  if (before?.room !== roomOf(id)) return
  if (keep) return keepSession()
  await showLook(before.look as Look, null, () => groupsOf(id), () => location.hash !== `#/m/${id}`)
  useLayout.setState({ toast: 'Your own view is back' })
}

/** `ready`: the recording is shown as this person has left it. `live`: the address says to take part. */
export function useLiveSession(id: string, ready: boolean, live: boolean) {
  useEffect(() => { if (ready && live) return startLive(id) }, [id, ready, live])
  useEffect(() => {
    const keep = keepsView()
    if (!live) void comeBack(id, keep)
  }, [id, live])
}
