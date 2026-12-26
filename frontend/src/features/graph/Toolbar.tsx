import { useEffect, useState } from 'react'
import { formatDelta, formatSeconds, parseSeconds } from '../../shared/format'
import { IconButton, type IconName } from '../../shared/ui'
import { PlayButton, PlaySpeed } from '../analysis/PlayControls'
import { type Command, hint, run } from '../workspace/shortcuts'
import { type ProbeName, useWorkspace } from '../workspace/store'
import { dataTime } from './scaling'

const Tool = ({ icon, command, disabled }: { icon: IconName; command: Command; disabled?: boolean }) => (
  <IconButton icon={icon} label={hint(command)} disabled={disabled} onClick={() => run(command)} />
)

const Choice = ({ command, on, children }: { command: Command; on: boolean; children: string }) => (
  <button type="button" aria-pressed={on} title={hint(command)} onClick={() => run(command)}>{children}</button>
)

export function Toolbar() {
  const state = useWorkspace()
  const { panes, probes, probeCount, history, samples, active, axisMode, single, show } = state
  const { stack, overlay } = useWorkspace.getState()
  const empty = !panes.length
  const shared = panes.length === 1 && panes[0]!.signals.length > 1
  const separate = !empty && panes.every((p) => p.signals.length === 1)
  return (
    <div className="toolbar" role="toolbar" aria-label="Graph tools">
      <div className="tool-group">
        <Tool icon="undo" command="undo" disabled={!history.length} />
        <Tool icon="zoomIn" command="zoomIn" />
        <Tool icon="zoomOut" command="zoomOut" />
        <Tool icon="fitY" command="fit" />
        <Tool icon="target" command="data" disabled={!dataTime(state)} />
        <Tool icon="stack" command="stack" disabled={empty || separate} />
        <Tool icon="home" command="home" />
      </div>
      <div className="segmented" role="group" aria-label="Axes that zoom and fit change">
        <Choice command="x" on={axisMode === 'x'}>X</Choice>
        <Choice command="y" on={axisMode === 'y'}>Y</Choice>
        <Choice command="xy" on={axisMode === 'xy'}>XY</Choice>
      </div>
      <div className="segmented" role="group" aria-label="Signals that zoom and fit change">
        <Choice command="single" on={single}>Selected</Choice>
        <Choice command="multi" on={!single}>All</Choice>
      </div>
      <div className="segmented" role="group" aria-label="Lanes">
        <button type="button" aria-pressed={separate} title={hint('lanes')} onClick={stack}>Lanes</button>
        <button type="button" aria-pressed={shared} title={hint('lanes')} onClick={overlay}>One lane</button>
      </div>
      <div className="segmented" role="group" aria-label="Probes">
        <Choice command="cursor" on={probeCount === 1}>1 probe</Choice>
        <Choice command="cursors" on={probeCount === 2}>2 probes</Choice>
      </div>
      <div className="tool-group">
        <IconButton icon="only" className={show === 'only' ? 'on' : ''} aria-pressed={show === 'only'} label={hint('only')} disabled={!active} onClick={() => run('only')} />
        <IconButton icon="dots" className={samples ? 'on' : ''} aria-pressed={samples} label={hint('marks')} onClick={() => run('marks')} />
        <Tool icon="stepBack" command="sampleBack" disabled={empty || !probeCount} />
        <Tool icon="stepOn" command="sampleOn" disabled={empty || !probeCount} />
        <Tool icon="bookmark" command="bookmark" />
        <Tool icon="camera" command="image" disabled={empty} />
        <Tool icon="video" command="video" disabled={empty} />
      </div>
      <span className="spacer" />
      <div className="probe-times">
        <div className="tool-group play"><PlayButton /><PlaySpeed /></div>
        {probes && probeCount > 0 && <>
          <ProbeTime name="p1" />
          {probeCount === 2 && <ProbeTime name="p2" />}
          {probeCount === 2 && <span title={`Time from P1 to P2${probes.p1 === probes.p2 ? '' : `, 1/Δt = ${frequency(probes.p2 - probes.p1)}`}`}><b>Δt</b> {formatDelta(probes.p2 - probes.p1)}</span>}
          {probeCount === 2 && probes.p1 !== probes.p2 && <span className="frequency" title="1 / Δt"><b>1/Δt</b> {frequency(probes.p2 - probes.p1)}</span>}
        </>}
      </div>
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
