import { create } from 'zustand'
import { queryClient } from '../../api/queryClient'
import { download } from '../../shared/download'
import { startPlay, stopPlay, usePlay } from '../analysis/play'
import { useLayout } from '../workspace/shortcuts'
import { type Range, useWorkspace } from '../workspace/store'
import { useHover } from './hover'
import { drawPicture, graphStage, openFile, pictureSize } from './image'
import { movingPanel, videoType } from './videoOptions'

const FRAMES = 30 // per second
const WIDEST = 2560 // px. More is slow to draw, and few players show it
const SETTLE = 200 // ms until the curves of another time range are asked for
const PATIENCE = 15_000 // ms. Then it goes on without the data that does not come
const LAST = 500 // ms that the last picture stays

/** Null: no video is being made. */
export const useFilm = create<{ film: { range: Range; speed: number; waiting: boolean } | null }>()(() => ({ film: null }))

let finish: ((save: boolean) => void) | null = null
export const endFilm = (save: boolean) => finish?.(save)

const pause = (ms: number) => new Promise((done) => setTimeout(done, ms))
const MOVING = new Set<unknown>(['series', 'vehicle', 'surroundings'])

/** Whether something is still read that will be in the picture. */
const reading = () => queryClient.getQueryCache().findAll({ predicate: ({ queryKey, state }) => MOVING.has(queryKey[0]) && state.fetchStatus === 'fetching' && !state.data }).length > 0

/** The server is still converting signals that are shown. */
const converting = () => queryClient.getQueryCache().findAll({ type: 'active' }).some(({ state }) => {
  const data = state.data as { status?: string; signals?: { status?: string }[] } | undefined
  return data?.status === 'pending' || (Array.isArray(data?.signals) && data.signals.some((x) => x.status === 'pending'))
})

async function settled(finished: () => boolean) {
  await pause(SETTLE)
  for (const start = performance.now(); (reading() || converting() || queryClient.isFetching()) && !finished() && performance.now() - start < PATIENCE;) await pause(50)
  await pause(60) // drawn too
}

/**
 * Plays P1 through the range and records the graph, and the lower panel if wanted. The video
 * stands still while new data is read or the tab is hidden, so none of this can be seen in it.
 */
export async function film(range: Range, speed: number, withPanel: boolean) {
  const type = videoType()
  if (!type || useFilm.getState().film) return
  stopPlay()
  const { probes, probeCount, activeProbe, view, history } = useWorkspace.getState()
  const chosen = usePlay.getState().speed
  let answer: boolean | null = null // whether to save it, once it is decided
  finish = (save) => { answer ??= save }
  const finished = () => answer !== null
  let recorder: MediaRecorder | null = null
  let stream: MediaStream | null = null
  const onHide = () => { if (document.hidden) hold(true) }
  let waiting = false
  const hold = (on: boolean) => {
    if (waiting === on) return
    waiting = on
    useFilm.setState((s) => ({ film: s.film && { ...s.film, waiting: on } }))
    if (on) stopPlay()
    if (recorder && recorder.state !== 'inactive') { if (on) recorder.pause(); else recorder.resume() }
    if (!on) startPlay(range.end)
  }
  try {
    useFilm.setState({ film: { range, speed, waiting: true } })
    useHover.setState({ at: null, id: null })
    usePlay.setState({ speed })
    useWorkspace.getState().setProbeCount(probeCount || 1)
    useWorkspace.getState().setProbe('p1', range.start)
    useWorkspace.getState().showProbe()
    await settled(finished)
    if (finished()) return

    const panel = withPanel ? movingPanel() : null
    // Asked for in every picture, because the panel can be drawn anew.
    const parts = () => [graphStage(), ...(panel ? [movingPanel()].filter((x) => x !== null) : [])]
    const { width, height } = pictureSize(parts())
    const ratio = Math.min(Math.max(devicePixelRatio, 1), WIDEST / width)
    const canvas = document.createElement('canvas')
    canvas.width = Math.round((width * ratio) / 2) * 2 // video needs even numbers
    canvas.height = Math.round((height * ratio) / 2) * 2
    drawPicture(canvas, parts())

    stream = canvas.captureStream(FRAMES)
    const bits = canvas.width * canvas.height * FRAMES * 0.07
    recorder = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: Math.min(Math.max(bits, 2e6), 14e6) })
    const pieces: Blob[] = []
    let failure: string | null = null
    recorder.ondataavailable = (e) => { if (e.data.size) pieces.push(e.data) }
    recorder.onerror = (e) => { failure = (e as ErrorEvent).message || 'the browser stopped'; answer ??= false }
    recorder.start(1000)
    document.addEventListener('visibilitychange', onHide)
    startPlay(range.end)

    let drawnView = useWorkspace.getState().view
    let last = 0
    while (!finished()) {
      const now = await new Promise<number>(requestAnimationFrame)
      const s = useWorkspace.getState()
      if (s.view !== drawnView || reading() || document.hidden) {
        hold(true)
        drawnView = s.view
        await settled(finished)
        if (document.hidden || finished()) continue
        drawPicture(canvas, parts())
        hold(false)
        continue
      }
      if (waiting) hold(false)
      if (!usePlay.getState().playing) break // at the end
      if (now - last < 1000 / FRAMES - 4) continue
      last = now
      drawPicture(canvas, parts())
    }
    if (!finished()) {
      drawPicture(canvas, parts())
      await pause(LAST)
      answer ??= true
    }
    stopPlay()
    const stopped = new Promise((done) => { recorder!.onstop = done })
    if (recorder.state !== 'inactive') { recorder.stop(); await stopped }
    if (failure) throw new Error(failure)
    if (answer) {
      const blob = new Blob(pieces, { type })
      download(blob, `${openFile().replace(/\.[^.]*$/, '')}.${type.includes('mp4') ? 'mp4' : 'webm'}`)
      useLayout.setState({ toast: 'The video is saved.' })
    }
  } catch (error) {
    useLayout.setState({ notice: `The video could not be created: ${(error as Error).message}` })
  } finally {
    document.removeEventListener('visibilitychange', onHide)
    stopPlay()
    if (recorder && recorder.state !== 'inactive') recorder.stop()
    stream?.getTracks().forEach((track) => track.stop())
    finish = null
    usePlay.setState({ speed: chosen })
    useWorkspace.setState({ probes, probeCount, activeProbe, view, history, dragging: false })
    useFilm.setState({ film: null })
  }
}
