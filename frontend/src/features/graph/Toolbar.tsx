import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { formatDelta, formatSeconds, parseSeconds } from '../../shared/format'
import { IconButton } from '../../shared/ui'
import { type ProbeName, useWorkspace } from '../workspace/store'

/** Moves the active probe to the neighbouring sample of the selected (or first) signal. */
export async function stepSample(measurementId: string, forward: boolean) {
  const s = useWorkspace.getState()
  const id = s.active ?? s.panes[0]?.signals[0]
  if (!id || !s.probes) return
  const { t_ns } = await api.step(measurementId, id, s.probes[s.activeProbe], forward)
  if (t_ns === null) return
  s.setProbe(s.activeProbe, t_ns)
  s.showProbe()
}

export function Toolbar({ measurementId }: { measurementId: string }) {
  const { panes, probes, activeProbe, history, samples, yRanges } = useWorkspace()
  const { back, zoom, fit, fitY, toggleSamples, stack, overlay } = useWorkspace.getState()
  const shared = panes.length === 1 && panes[0]!.signals.length > 1
  const separate = panes.length > 0 && panes.every((p) => p.signals.length === 1)
  return (
    <div className="toolbar" role="toolbar" aria-label="Graph tools">
      <div className="tool-group">
        <IconButton icon="undo" label="Back to the previous view (Backspace)" disabled={!history.length} onClick={back} />
        <IconButton icon="zoomIn" label="Zoom in (+)" onClick={() => zoom(0.5)} />
        <IconButton icon="zoomOut" label="Zoom out (−)" onClick={() => zoom(2)} />
        <IconButton icon="fitTime" label="Show the whole recording (F)" onClick={fit} />
        <IconButton icon="fitY" label="Fit all Y axes (Y)" disabled={!Object.keys(yRanges).length} onClick={fitY} />
      </div>
      <div className="segmented" role="group" aria-label="Lanes">
        <button type="button" aria-pressed={separate} onClick={stack}>Separate lanes</button>
        <button type="button" aria-pressed={shared} onClick={overlay}>One lane</button>
      </div>
      <button type="button" className="toggle" aria-pressed={samples} onClick={toggleSamples} title="Show sample points, and the details of the sample at the pointer">Samples</button>
      <div className="tool-group">
        <IconButton icon="stepBack" label={`Move ${activeProbe.toUpperCase()} to the previous sample (,)`} disabled={!panes.length} onClick={() => stepSample(measurementId, false)} />
        <IconButton icon="stepOn" label={`Move ${activeProbe.toUpperCase()} to the next sample (.)`} disabled={!panes.length} onClick={() => stepSample(measurementId, true)} />
      </div>
      <span className="spacer" />
      {probes && (
        <div className="probe-times">
          <ProbeTime name="p1" />
          <ProbeTime name="p2" />
          <span title="Time from P1 to P2"><b>Δt</b> {formatDelta(probes.p2 - probes.p1)}</span>
          {probes.p1 !== probes.p2 && <span className="frequency" title="1 / Δt"><b>1/Δt</b> {frequency(probes.p2 - probes.p1)}</span>}
        </div>
      )}
    </div>
  )
}

function frequency(ns: number): string {
  const hz = 1e9 / Math.abs(ns)
  const [value, unit] = hz >= 1e6 ? [hz / 1e6, 'MHz'] : hz >= 1e3 ? [hz / 1e3, 'kHz'] : [hz, 'Hz']
  return `${Number(value.toPrecision(4))} ${unit}`
}

/** Shows the exact time of a probe, and moves it to a typed time. */
function ProbeTime({ name }: { name: ProbeName }) {
  const t = useWorkspace((s) => s.probes![name])
  const active = useWorkspace((s) => s.activeProbe === name)
  const { setProbe, setActiveProbe } = useWorkspace.getState()
  const [text, setText] = useState(formatSeconds(t))
  useEffect(() => setText(formatSeconds(t)), [t])
  function commit() {
    const value = parseSeconds(text)
    if (value === null) setText(formatSeconds(t))
    else if (value !== t) setProbe(name, value)
  }
  return (
    <label className={`probe-time ${name} ${active ? 'active' : ''}`}>
      <b>{name.toUpperCase()}</b>
      <input value={text} aria-label={`Time of ${name.toUpperCase()} in seconds`} onFocus={(e) => { setActiveProbe(name); e.target.select() }}
        onChange={(e) => setText(e.target.value)} onBlur={commit}
        onKeyDown={(e) => { if (e.key === 'Enter') { commit(); e.currentTarget.blur() } else if (e.key === 'Escape') { setText(formatSeconds(t)); e.currentTarget.blur() } }} />
      s
    </label>
  )
}
