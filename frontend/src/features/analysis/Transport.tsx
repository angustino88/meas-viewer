import { type KeyboardEvent, type ReactNode, useMemo } from 'react'
import { useShallow } from 'zustand/react/shallow'
import type { RecordingVideo } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { IconButton } from '../../shared/ui'
import { type ProbeName, useWorkspace } from '../workspace/store'
import { useBookmarks } from './bookmarks'
import { autoStep, STEPS, stepPlay, usePlay } from './play'
import { PlayButton, PlaySpeed } from './PlayControls'

/** The bar below the picture of the car and of the video. `whole`: with the button to play, which the graph above has already. */
export function Transport({ whole, children }: { whole: boolean; children?: ReactNode }) {
  const step = usePlay((s) => s.step)
  const auto = useWorkspace((s) => autoStep(s.view))
  const part = whole ? '' : 'full-only'
  return (
    <div className="transport" role="toolbar" aria-label="Player">
      <IconButton icon="stepBack" label={`P1 ${step ?? auto} s back`} onClick={() => stepPlay(-1)} />
      <span className={part}><PlayButton /></span>
      <IconButton icon="stepOn" label={`P1 ${step ?? auto} s on`} onClick={() => stepPlay(1)} />
      <select aria-label="Step of the two buttons" title="How far the two step buttons move P1. Auto follows the zoom of the graph." value={step ?? ''} onChange={(e) => usePlay.setState({ step: Number(e.target.value) || null })}>
        <option value="">Step: auto ({auto} s)</option>
        {STEPS.map((s) => <option key={s} value={s}>Step: {s} s</option>)}
      </select>
      <span className={part}><PlaySpeed /></span>
      {children}
    </div>
  )
}

/** The time of the probe that a picture shows. */
export function TimeNow({ probe }: { probe: ProbeName }) {
  const t = useWorkspace((s) => s.probes?.[probe])
  return <output className="time-now" title={`Time of ${probe.toUpperCase()}`}>{t === undefined ? '–' : `${formatSeconds(t, 3)} s`}</output>
}

/** The whole recording as a bar: drag it to move the probe. The part with a video is marked, and so are the bookmarks. */
export function Timeline({ measurementId, video, probe }: { measurementId: string; video: RecordingVideo; probe: ProbeName }) {
  const { full, t } = useWorkspace(useShallow((s) => ({ full: s.full, t: s.probes?.[probe] })))
  const bookmarks = useBookmarks(measurementId).data
  const at = useMemo(() => {
    const length = full ? full.end - full.start : 0
    return (ns: number) => (full && length > 0 ? Math.min(Math.max((ns - full.start) / length, 0), 1) * 100 : 0)
  }, [full])
  if (!full) return <span className="spacer" />
  const { setProbe, showProbe } = useWorkspace.getState()
  const settle = () => { // the exact values are read now
    const now = useWorkspace.getState()
    if (!now.dragging || !now.probes) return
    setProbe(probe, now.probes[probe])
    showProbe()
  }
  function keys(e: KeyboardEvent) {
    const to = { Home: full!.start, End: full!.end }[e.key]
    const by = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key] as -1 | 1 | undefined
    if (to === undefined && !by) return
    e.preventDefault()
    e.stopPropagation() // the graph uses these keys too
    if (by) return stepPlay(by, probe)
    setProbe(probe, to!)
    showProbe()
  }
  const [from, end] = [at(video.start_ns), at(video.start_ns + video.duration_ns)]
  return (
    <span className="timeline">
      <i className="with-video" style={{ left: `${from}%`, width: `${end - from}%` }} />
      <i className="done" style={{ width: `${at(t ?? full.start)}%` }} />
      {bookmarks?.map((b) => <i key={b.id} className="mark" style={{ left: `${at(b.start_ns)}%` }} />)}
      <input type="range" min={full.start} max={full.end} step="any" value={t ?? full.start} aria-label={`Time of ${probe.toUpperCase()} in the recording`} aria-valuetext={`${formatSeconds(t ?? full.start, 3)} s`}
        title="Drag to move through the recording. The dark part has a video, and the marks above are bookmarks"
        onChange={(e) => setProbe(probe, Math.round(Number(e.target.value)), true)} onPointerUp={settle} onPointerCancel={settle} onKeyUp={settle} onBlur={settle} onKeyDown={keys} />
    </span>
  )
}
