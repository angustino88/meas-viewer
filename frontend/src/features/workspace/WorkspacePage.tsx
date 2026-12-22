import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { Group as PanelGroup, Panel, Separator } from 'react-resizable-panels'
import { api } from '../../api/client'
import { formatCount, formatDelta, formatSeconds, formatStart } from '../../shared/format'
import { IconButton, Notice, Spinner, ThemeButton } from '../../shared/ui'
import { TracePanel } from '../trace/TracePanel'
import { Explorer } from './Explorer'
import { PlotArea } from './PlotArea'
import { ProbeTable } from './ProbeTable'
import { type ProbeName, useWorkspace } from './store'

export function WorkspacePage({ id }: { id: string }) {
  const { reset, setDuration } = useWorkspace.getState()
  const measurement = useQuery({ queryKey: ['measurement', id], queryFn: () => api.open(id), staleTime: Infinity })
  const channels = useQuery({ queryKey: ['channels', id], queryFn: () => api.channels(id), staleTime: Infinity, enabled: measurement.isSuccess })

  useEffect(() => { reset(); return reset }, [reset])
  const duration = measurement.data?.duration_ns
  useEffect(() => { if (duration) setDuration(duration) }, [duration, setDuration])
  useKeyboard()

  if (measurement.error) {
    return (
      <div className="center">
        <Notice tone="error">{measurement.error.message}</Notice>
        <a href="#/">Back to all files</a>
      </div>
    )
  }
  if (!measurement.data) return <div className="center"><Spinner label="Opening file" /></div>

  const m = measurement.data
  const canLog = m.frame_count !== null
  const charts = (
    <PanelGroup orientation="vertical">
      <Panel minSize={140}><PlotArea measurementId={id} canLog={canLog} /></Panel>
      <Separator className="separator horizontal" />
      <Panel defaultSize="30%" minSize={70}><ProbeTable measurementId={id} /></Panel>
    </PanelGroup>
  )
  return (
    <div className="workspace">
      <header className="topbar">
        <IconButton icon="back" label="All files" onClick={() => { location.hash = '#/' }} />
        <h1 title={m.filename}>{m.filename}</h1>
        <span className="muted small">
          {m.start_time_ns && formatStart(m.start_time_ns, !canLog)}
          {canLog && ` · ${formatCount(m.frame_count!)} frames`}
          {!m.mine && ` · shared by ${m.owner}`}
        </span>
        <div className="spacer" />
        <Probes />
        <ThemeButton />
      </header>
      {m.warnings.length > 0 && <Notice tone="warning">{m.warnings.join(' ')}</Notice>}
      <PanelGroup orientation="horizontal" className="body">
        <Panel defaultSize={290} minSize={200} maxSize="50%">
          <Explorer measurementId={id} groups={channels.data} error={channels.error?.message} canLog={canLog} mine={m.mine} />
        </Panel>
        <Separator className="separator vertical" />
        <Panel minSize={360}>
          {canLog ? (
            <PanelGroup orientation="vertical">
              <Panel defaultSize="55%" minSize={160}>{charts}</Panel>
              <Separator className="separator horizontal" />
              <Panel minSize={120}><TracePanel m={m} groups={channels.data ?? []} /></Panel>
            </PanelGroup>
          ) : charts}
        </Panel>
      </PanelGroup>
    </div>
  )
}

function Probes() {
  const { probes, activeProbe, view } = useWorkspace()
  const { setActiveProbe, setProbe, fit, zoom } = useWorkspace.getState()
  if (!probes || !view) return null

  function show(name: ProbeName) {
    setActiveProbe(name)
    const outside = probes![name] < view!.start || probes![name] > view!.end
    if (outside) setProbe(name, (view!.start + view!.end) / 2)
  }
  return (
    <div className="probe-readout">
      {(['p1', 'p2'] as const).map((name) => (
        <button key={name} type="button" className={`probe-button ${name} ${activeProbe === name ? 'active' : ''}`}
          aria-pressed={activeProbe === name} onClick={() => show(name)}
          title={`Select ${name.toUpperCase()}. If it is outside the view, it moves to the center. Arrow keys move it.`}>
          <b>{name.toUpperCase()}</b> <span className="number">{formatSeconds(probes[name])}</span> s
        </button>
      ))}
      <span className="delta"><b>Δt</b> <span className="number">{formatDelta(probes.p2 - probes.p1)}</span></span>
      <button type="button" onClick={() => zoom(0.5)}>Zoom in</button>
      <button type="button" onClick={() => zoom(2)}>Zoom out</button>
      <button type="button" onClick={fit}>Fit</button>
    </div>
  )
}

/** 1/2 select a probe, arrows move it, + and - zoom, F shows everything. */
function useKeyboard() {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement
      if (e.ctrlKey || e.metaKey || e.altKey || target.closest('input, select, textarea, [role=grid]')) return
      const s = useWorkspace.getState()
      if (!s.view || !s.probes) return
      const step = ((s.view.end - s.view.start) / 1000) * (e.shiftKey ? 20 : 1)
      const at = s.probes[s.activeProbe]
      if (e.key === 'ArrowLeft') s.setProbe(s.activeProbe, at - Math.max(step, 1))
      else if (e.key === 'ArrowRight') s.setProbe(s.activeProbe, at + Math.max(step, 1))
      else if (e.key === '1') s.setActiveProbe('p1')
      else if (e.key === '2') s.setActiveProbe('p2')
      else if (e.key === '+' || e.key === '=') s.zoom(0.5)
      else if (e.key === '-') s.zoom(2)
      else if (e.key === 'f') s.fit()
      else return
      e.preventDefault()
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [])
}
