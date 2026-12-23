import { type FormEvent, useState } from 'react'
import { formatSeconds, parseSeconds } from '../../shared/format'
import { Dialog } from '../../shared/ui'
import { useLayout } from './shortcuts'
import { useWorkspace } from './store'

/** Exact limits of the time axis, the same for all lanes. */
export function TimeDialog() {
  const open = useLayout((s) => s.time)
  const close = () => useLayout.setState({ time: false })
  return <Dialog title="Time axis" open={open} onClose={close}><Limits done={close} /></Dialog>
}

function Limits({ done }: { done: () => void }) {
  const { view, full, rescale } = useWorkspace.getState()
  const [start, setStart] = useState(formatSeconds(view!.start))
  const [end, setEnd] = useState(formatSeconds(view!.end))
  const range = { start: parseSeconds(start, true), end: parseSeconds(end, true) }
  const problem = range.start === null || range.end === null ? 'Enter both times in seconds.'
    : range.end <= range.start ? 'The end must be later than the start.'
    : range.start >= full!.end || range.end <= full!.start ? `There are signals from ${formatSeconds(full!.start, 3)} to ${formatSeconds(full!.end, 3)} s.` : null

  function submit(e: FormEvent) {
    e.preventDefault()
    if (problem) return
    rescale({ view: { start: Math.max(range.start!, full!.start), end: Math.min(range.end!, full!.end) } })
    done()
  }
  return (
    <form className="time-limits" onSubmit={submit}>
      <label>Start in s<input value={start} onFocus={(e) => e.target.select()} onChange={(e) => setStart(e.target.value)} /></label>
      <label>End in s<input value={end} onFocus={(e) => e.target.select()} onChange={(e) => setEnd(e.target.value)} /></label>
      <p className="error-text" role="status">{problem}</p>
      <button type="submit" className="primary" disabled={!!problem}>Show this range</button>
    </form>
  )
}
