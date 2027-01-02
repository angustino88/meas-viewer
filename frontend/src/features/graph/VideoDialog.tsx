import { type FormEvent, useEffect, useRef, useState } from 'react'
import { formatSeconds } from '../../shared/format'
import { Dialog } from '../../shared/ui'
import { useLayout } from '../workspace/shortcuts'
import { type Range, useWorkspace } from '../workspace/store'
import { endFilm, film, useFilm } from './video'
import { goodSpeed, lengthOf, movingPanel, speedsFor, videoType } from './videoOptions'

/** What the video shall show, and how far it is while it is made. */
export function VideoDialog() {
  const open = useLayout((s) => s.filming)
  const running = useFilm((s) => s.film !== null)
  const close = () => useLayout.setState({ filming: false })
  return (
    <>
      <Dialog title="Save a video" open={open} onClose={close} className="video-dialog"><Form done={close} /></Dialog>
      {running && <Progress />}
    </>
  )
}

const RANGES = { view: 'Visible time', probes: 'P1 to P2', full: 'Whole recording' }
const lengthText = (s: number) => (s < 90 ? `${Number(s.toPrecision(2))} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`)

function Form({ done }: { done: () => void }) {
  const { view, full, probes, probeCount } = useWorkspace.getState()
  const { bottom } = useLayout.getState()
  const [name, setName] = useState<keyof typeof RANGES>('view')
  const [chosen, setSpeed] = useState<number | null>(null)
  const [panel, setPanel] = useState(true)
  const between = probeCount === 2 && probes!.p1 !== probes!.p2
  const range: Range = name === 'view' ? view! : name === 'full' ? full! : { start: Math.min(probes!.p1, probes!.p2), end: Math.max(probes!.p1, probes!.p2) }
  const speeds = speedsFor(range)
  const speed = chosen !== null && speeds.includes(chosen) ? chosen : goodSpeed(range)
  const can = movingPanel() !== null
  const type = videoType()

  function submit(e: FormEvent) {
    e.preventDefault()
    done()
    void film(range, speed, can && panel)
  }
  if (!type) return <p className="error-text">This browser does not support video creation. Use a current version of Chrome, Edge, Firefox or Safari.</p>
  return (
    <form onSubmit={submit}>
      <p>P1 moves through the signals, and everything that follows it is recorded.</p>
      <div className="form-row"><span>Time</span>
        <div>
          <div className="segmented" role="group" aria-label="Time">
            {(Object.keys(RANGES) as (keyof typeof RANGES)[]).map((r) => <button key={r} type="button" aria-pressed={name === r} disabled={r === 'probes' && !between} onClick={() => setName(r)}>{RANGES[r]}</button>)}
          </div>
          <p className="muted small">{formatSeconds(range.start, 3)} s to {formatSeconds(range.end, 3)} s</p>
        </div>
      </div>
      <label className="form-row"><span>Speed</span>
        <span>
          <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
            {speeds.map((s) => <option key={s} value={s}>{s < 0.001 ? s.toFixed(6).replace(/0+$/, '') : s}×{s === 1 ? ', as recorded' : ''}</option>)}
          </select>
          {' '}<b>{speeds.length ? `about ${lengthText(lengthOf(range, speed))} long` : ''}</b>
        </span>
      </label>
      <div className="form-row"><span>Panel</span>
        <div>
          <label><input type="checkbox" checked={can && panel} disabled={!can} onChange={(e) => setPanel(e.target.checked)} /> {!can ? 'The panel below the graph' : bottom === 'xy' ? 'XY plot below the graph' : 'Vehicle below the graph'}</label>
          {!can && <p className="muted small">Open <b>Vehicle</b> or <b>XY plot</b> first to have it in the video.</p>}
        </div>
      </div>
      <footer>
        <span className="muted small">Making it takes a bit longer than the video. It waits while another tab is in front.</span>
        <button type="submit" className="primary" disabled={!speeds.length}>Create video</button>
      </footer>
    </form>
  )
}

/** Stands over the page, so that nothing in the graph can be touched. It is not in the video itself. */
function Progress() {
  const dialog = useRef<HTMLDialogElement>(null)
  const current = useFilm((s) => s.film)
  const at = useWorkspace((s) => s.probes?.p1 ?? 0)
  useEffect(() => { dialog.current!.showModal() }, [])
  if (!current) return null
  const { range, speed, waiting } = current
  const share = Math.min(Math.max((at - range.start) / (range.end - range.start), 0), 1)
  const length = lengthOf(range, speed)
  return (
    <dialog ref={dialog} className="filming" aria-label="The video is being created" onCancel={(e) => { e.preventDefault(); endFilm(false) }}>
      <div>
        <progress value={share} />
        <output>{waiting ? 'Reading the signals' : `${lengthText(Math.round(share * length))} of ${lengthText(length)}`}</output>
        <button type="button" className="primary" onClick={() => endFilm(true)}>Stop and save</button>
        <button type="button" onClick={() => endFilm(false)}>Cancel</button>
      </div>
    </dialog>
  )
}
