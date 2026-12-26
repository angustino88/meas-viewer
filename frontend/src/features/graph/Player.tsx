import { useEffect, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { formatDelta, formatSeconds, parseSeconds } from '../../shared/format'
import { PlayButton, PlaySpeed } from '../analysis/PlayControls'
import { type ProbeName, useWorkspace } from '../workspace/store'
import { Tool } from './Toolbar'

/** Below the overview, as in a video player: plays the recording, and shows where the probes are. */
export function Player() {
  const { probes, probeCount, empty } = useWorkspace(useShallow((s) => ({ probes: s.probes, probeCount: s.probeCount, empty: !s.panes.length })))
  const two = probeCount === 2
  return (
    <div className="player" role="toolbar" aria-label="Player and probes">
      <div className="player-buttons">
        <Tool icon="stepBack" command="sampleBack" disabled={empty || !probeCount} />
        <PlayButton />
        <Tool icon="stepOn" command="sampleOn" disabled={empty || !probeCount} />
        <PlaySpeed />
      </div>
      {probes && probeCount > 0 && (
        <div className="probe-times">
          <ProbeTime name="p1" />
          {two && <ProbeTime name="p2" />}
          {two && <span title={`Time from P1 to P2${probes.p1 === probes.p2 ? '' : `, 1/Δt = ${frequency(probes.p2 - probes.p1)}`}`}><b>Δt</b> {formatDelta(probes.p2 - probes.p1)}</span>}
          {two && probes.p1 !== probes.p2 && <span className="frequency" title="1 / Δt"><b>1/Δt</b> {frequency(probes.p2 - probes.p1)}</span>}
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
    const value = parseSeconds(text, true)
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
