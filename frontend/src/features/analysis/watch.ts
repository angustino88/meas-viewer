import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { RecordingVideo, Status } from '../../api/types'

const key = (measurementId: string) => ['video', measurementId]
export const isBusy = (status: Status | undefined) => status === 'UPLOADING' || status === 'QUEUED' || status === 'INDEXING'
export const useVideo = (measurementId: string) => useQuery({
  queryKey: key(measurementId), queryFn: () => api.video(measurementId),
  refetchInterval: (q) => (isBusy(q.state.data?.coming?.status) ? 1000 : false),
})
export const reloadVideo = (measurementId: string) => queryClient.invalidateQueries({ queryKey: key(measurementId) })

const LATE = 0.25 // s that a playing video may be away from P1. Less is made up by playing a little faster or slower
const SAME = 0.002 // s. A browser can round the time that it was given

export interface Aim {
  place: 'before' | 'inside' | 'after' // of the video, where the probe is
  seek: number | null // s in the video
  rate: number | null // null: the video stands still
}

/**
 * What the video has to do so that it shows the time `t` of the recording. `now` is where it is, in s, and `speed`
 * how fast P1 moves, null when it does not move by itself. A playing video is not set to each new time, because
 * browsers show a video smoothly only when they play it themselves.
 */
export function aim(t: number, { start_ns, duration_ns }: Pick<RecordingVideo, 'start_ns' | 'duration_ns'>, now: number, speed: number | null): Aim {
  const wanted = (t - start_ns) / 1e9
  const length = duration_ns / 1e9
  const place = wanted < 0 ? 'before' : wanted > length ? 'after' : 'inside'
  // At the very end some browsers show nothing.
  const at = Math.min(Math.max(wanted, 0), Math.max(length - 0.001, 0))
  if (speed === null || place !== 'inside') return { place, seek: Math.abs(at - now) > SAME ? at : null, rate: null }
  const behind = at - now
  if (Math.abs(behind) > LATE * Math.max(speed, 1)) return { place, seek: at, rate: speed }
  return { place, seek: null, rate: speed * (1 + Math.min(Math.max(behind / Math.max(speed, 1), -0.1), 0.1)) }
}
