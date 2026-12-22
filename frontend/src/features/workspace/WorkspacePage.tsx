import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Group as PanelGroup, Panel, Separator } from 'react-resizable-panels'
import { api } from '../../api/client'
import type { Measurement } from '../../api/types'
import { formatCount, formatSeconds, formatStart } from '../../shared/format'
import { FormatBadge, IconButton, Notice, Spinner, ThemeButton } from '../../shared/ui'
import { GraphWindow } from '../graph/GraphWindow'
import { stepSample } from '../graph/Toolbar'
import { MethodSelect, StatisticsTable } from '../graph/StatisticsTable'
import { UserMenu } from '../login/Login'
import { TracePanel } from '../trace/TracePanel'
import { Explorer } from './Explorer'
import { useWorkspace } from './store'

export function WorkspacePage({ id }: { id: string }) {
  const { reset, setDuration } = useWorkspace.getState()
  const measurement = useQuery({ queryKey: ['measurement', id], queryFn: () => api.open(id), staleTime: Infinity })
  const channels = useQuery({ queryKey: ['channels', id], queryFn: () => api.channels(id), staleTime: Infinity, enabled: measurement.isSuccess })
  const full = useWorkspace((s) => s.full)
  const [browser, setBrowser] = useState(true)
  const [bottom, setBottom] = useState<'trace' | 'statistics' | null>(null)

  useEffect(() => { reset(); return reset }, [reset])
  const duration = measurement.data?.duration_ns
  useEffect(() => { if (duration) setDuration(duration) }, [duration, setDuration])
  const canLog = measurement.data ? measurement.data.frame_count !== null : null
  useEffect(() => { if (canLog !== null) setBottom(canLog ? 'trace' : 'statistics') }, [canLog])
  useKeyboard(id)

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
  const graph = <GraphWindow measurementId={id} canLog={!!canLog} />
  const groups = channels.data ?? []
  return (
    <div className="workspace">
      <header className="appbar">
        <IconButton icon="back" label="All files" onClick={() => { location.hash = '#/' }} />
        <FormatBadge format={m.format} />
        <h1 title={m.filename}>{m.filename}</h1>
        <Facts m={m} canLog={!!canLog} duration={full?.end ?? m.duration_ns} />
        <span className="spacer" />
        <IconButton icon="sidebar" className={browser ? 'on' : ''} label={browser ? 'Hide the signal list' : 'Show the signal list'} aria-pressed={browser} onClick={() => setBrowser(!browser)} />
        <IconButton icon="panel" className={bottom ? 'on' : ''} label={bottom ? 'Hide the lower panel' : 'Show the lower panel'} aria-pressed={!!bottom} onClick={() => setBottom(bottom ? null : canLog ? 'trace' : 'statistics')} />
        <ThemeButton />
        <UserMenu />
      </header>
      {m.warnings.length > 0 && <Notice tone="warning">{m.warnings.join(' ')}</Notice>}
      <PanelGroup orientation="horizontal" className="body">
        {browser && (
          <>
            <Panel id="browser" defaultSize={264} minSize={190} maxSize="45%">
              <Explorer measurementId={id} groups={channels.data} error={channels.error?.message} canLog={!!canLog} mine={m.mine} />
            </Panel>
            <Separator className="separator vertical" />
          </>
        )}
        <Panel id="main" minSize={480}>
          <PanelGroup orientation="vertical">
            <Panel id="graph" minSize={220}>{graph}</Panel>
            {bottom && (
              <>
                <Separator className="separator horizontal" />
                <Panel id="bottom" defaultSize={canLog ? '40%' : '24%'} minSize={90}>
                  <section className="bottom">
                    <div className="tabs" role="tablist">
                      {canLog && <button type="button" role="tab" aria-selected={bottom === 'trace'} onClick={() => setBottom('trace')}>CAN trace</button>}
                      <button type="button" role="tab" aria-selected={bottom === 'statistics'} onClick={() => setBottom('statistics')}>Statistics P1 to P2</button>
                      <span className="spacer" />
                      {bottom === 'statistics' && <MethodSelect />}
                      <IconButton icon="close" label="Close panel" onClick={() => setBottom(null)} />
                    </div>
                    {canLog && <div className="tab-body" hidden={bottom !== 'trace'}><TracePanel m={m} groups={groups} shown={bottom === 'trace'} /></div>}
                    {bottom === 'statistics' && <div className="tab-body"><StatisticsTable measurementId={id} /></div>}
                  </section>
                </Panel>
              </>
            )}
          </PanelGroup>
        </Panel>
      </PanelGroup>
    </div>
  )
}

function Facts({ m, canLog, duration }: { m: Measurement; canLog: boolean; duration: number | null }) {
  return (
    <dl className="facts">
      {m.start_time_ns && <div><dt>Recorded</dt><dd>{formatStart(m.start_time_ns, !canLog)}</dd></div>}
      {duration !== null && <div><dt>Length</dt><dd>{formatSeconds(duration, 1)} s</dd></div>}
      {canLog && <div><dt>Frames</dt><dd>{formatCount(m.frame_count!)}</dd></div>}
      {!m.mine && <div><dt>Shared by</dt><dd>{m.owner}</dd></div>}
    </dl>
  )
}

/** 1/2 select a probe, arrows move it, comma and dot go from sample to sample, + - F Y and Backspace change the view, Delete removes a signal. */
function useKeyboard(measurementId: string) {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement
      if (e.ctrlKey || e.metaKey || e.altKey || target.closest('input, select, textarea, [role=grid]')) return
      const s = useWorkspace.getState()
      if (!s.view || !s.probes) return
      const step = Math.max(((s.view.end - s.view.start) / 1000) * (e.shiftKey ? 20 : 1), 1)
      const at = s.probes[s.activeProbe]
      switch (e.key) {
        case 'ArrowLeft': s.setProbe(s.activeProbe, at - step); break
        case 'ArrowRight': s.setProbe(s.activeProbe, at + step); break
        case ',': stepSample(measurementId, false).catch(() => {}); break
        case '.': stepSample(measurementId, true).catch(() => {}); break
        case '1': s.setActiveProbe('p1'); break
        case '2': s.setActiveProbe('p2'); break
        case '+': case '=': s.zoom(0.5); break
        case '-': s.zoom(2); break
        case 'f': s.fit(); break
        case 'y': s.fitY(); break
        case 'Backspace': s.back(); break
        case 'Escape': s.select(null); break
        case 'Delete': if (!s.active) return; s.remove(s.active); break
        default: return
      }
      e.preventDefault()
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [measurementId])
}
