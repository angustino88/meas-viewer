import { useQueries, useQuery } from '@tanstack/react-query'
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from 'react'
import { Group as PanelGroup, Panel, Separator, usePanelRef } from 'react-resizable-panels'
import { ApiError, api } from '../../api/client'
import type { Measurement } from '../../api/types'
import { formatCount, formatSeconds, formatStart } from '../../shared/format'
import { useTitle } from '../../shared/title'
import { FormatBadge, Icon, IconButton, type IconName, Notice, Spinner, ThemeButton } from '../../shared/ui'
import { useAi } from '../analysis/ai'
import { BusPanel } from '../analysis/BusPanel'
import { resetBus } from '../analysis/bus'
import { BookmarkDialog } from '../analysis/BookmarkDialog'
import { BookmarksPanel } from '../analysis/BookmarksPanel'
import { ComputedDialog } from '../analysis/ComputedDialog'
import { resetDiagnostics } from '../analysis/diagnostics'
import { DiagnosticsPanel } from '../analysis/DiagnosticsPanel'
import { useDidSignals } from '../analysis/didSignals'
import { resetEvents } from '../analysis/events'
import { EventsPanel } from '../analysis/EventsPanel'
import { HistogramPanel } from '../analysis/HistogramPanel'
import { SearchDialog } from '../analysis/SearchDialog'
import { SpectrumPanel } from '../analysis/SpectrumPanel'
import { TablePanel } from '../analysis/TablePanel'
import { resetValues } from '../analysis/values'
import { resetXy } from '../analysis/xy'
import { stopPlay } from '../analysis/play'
import { resetVehicle } from '../analysis/vehicle'
import { VehiclePanel } from '../analysis/VehiclePanel'
import { VideoPanel } from '../analysis/VideoPanel'
import { XyPanel } from '../analysis/XyPanel'
import { resetAssistant, useAnalyses, useAssistantSteps } from '../assistant/assistant'
import { CodePane, CodeWindow, useCodeBeside } from '../code/CodeWindow'
import { AssistantPanel } from '../assistant/AssistantPanel'
import { KnownProblems } from '../assistant/KnownProblems'
import { FeedbackButton } from '../feedback/FeedbackButton'
import { UploadsButton } from '../files/UploadList'
import { GraphWindow } from '../graph/GraphWindow'
import { VideoDialog } from '../graph/VideoDialog'
import { StatisticsPanel } from '../graph/StatisticsTable'
import { Guide } from '../guide/Guide'
import { LiveBar } from '../live/LiveBar'
import { LiveMenu } from '../live/LiveMenu'
import { useLiveSession } from '../live/live'
import { resetLive } from '../live/state'
import { UserMenu } from '../account/UserMenu'
import { NoAccess } from '../spaces/Access'
import { choose } from '../spaces/spaces'
import { resetTrace } from '../trace/state'
import { TracePanel } from '../trace/TracePanel'
import { OutButton, TraceIsAway, TraceWindow, WhereUsed } from '../trace/TraceWindow'
import { closeTraceWindow, useTraceWindow } from '../trace/window'
import { type Source } from './compare'
import { DisplayMenu } from './DisplayMenu'
import { Explorer } from './Explorer'
import { ChangesDialog } from '../changes/ChangesDialog'
import { ExportDialog } from './ExportDialog'
import { useHiddenNotes } from './notes'
import { keepOpen } from './openFiles'
import { Palette } from './Palette'
import { CompareDialog, Recordings } from './Recordings'
import { ShortcutHelp } from './ShortcutHelp'
import { TimeDialog } from './TimeDialog'
import { OpenFilesDialog } from './FileTabs'
import { leaveSession, useSession } from './session'
import { type BottomPanel, hint, isMoving, openRecording, run, useLayout, useShortcuts } from './shortcuts'
import { type Removed, useWorkspace } from './store'

const TALL = new Set<BottomPanel>(['table', 'histogram', 'spectrum', 'xy', 'vehicle', 'video', 'diagnostics', 'assistant'])
const sizes = { list: 264, tall: 45, code: 480 } // px, % and px. As they were in the file before
const GRAPH = 220 // px, its least height
const STRIP = 30 // px, the list of signals when it is closed
interface Tab { panel: BottomPanel; name: string; icon: IconName; can?: true } // `can`: only for CAN logs
/** What belongs together is next to each other: the bus, values, charts, the drive, and the assistant. */
const TABS: Tab[][] = [
  [{ panel: 'trace', name: 'Trace', icon: 'frames', can: true }, { panel: 'bus', name: 'Bus health', icon: 'checks', can: true }, { panel: 'diagnostics', name: 'Diagnostics', icon: 'plug', can: true }],
  [{ panel: 'statistics', name: 'Statistics', icon: 'sum' }, { panel: 'table', name: 'Table', icon: 'table' }, { panel: 'events', name: 'Events', icon: 'search' }, { panel: 'bookmarks', name: 'Bookmarks', icon: 'bookmark' }],
  [{ panel: 'histogram', name: 'Histogram', icon: 'bars' }, { panel: 'spectrum', name: 'Spectrum', icon: 'spectrum' }, { panel: 'xy', name: 'XY plot', icon: 'scatter' }],
  [{ panel: 'vehicle', name: 'Vehicle', icon: 'car' }, { panel: 'video', name: 'Video', icon: 'video' }],
  [{ panel: 'assistant', name: 'AI Assistant', icon: 'spark' }],
]

export function WorkspacePage({ id, live }: { id: string; live: boolean }) {
  const { reset, setDuration } = useWorkspace.getState()
  const measurement = useQuery({
    queryKey: ['measurement', id], queryFn: () => api.open(id), staleTime: Infinity,
    refetchInterval: ({ state: { error } }) => (error instanceof ApiError && error.status === 404 ? 5000 : false), // somebody can give access
  })
  const channels = useQuery({ queryKey: ['channels', id], queryFn: () => api.channels(id), staleTime: Infinity, enabled: measurement.isSuccess })
  const compared = useWorkspace((s) => s.compared)
  const others = useQueries({ queries: compared.map((c) => ({ queryKey: ['channels', c.id], queryFn: () => api.channels(c.id), staleTime: Infinity })) })
  const length = useWorkspace((s) => s.duration)
  const empty = useWorkspace((s) => !s.panes.length)
  const { list, bottom, together, notice, listed, marking } = useLayout()
  const away = useTraceWindow((s) => !!s.win) // the trace
  // These show a row in the trace. Then they are only hidden, so that they are as before when one comes back.
  const [used, setUsed] = useState({ bus: false, diagnostics: false })
  if ((bottom === 'bus' || bottom === 'diagnostics') && !used[bottom]) setUsed({ ...used, [bottom]: true })
  const setBottom = (bottom: BottomPanel | null) => useLayout.setState({ bottom })

  useEffect(() => {
    const clear = () => { reset(); resetEvents(); resetBus(); resetDiagnostics(); resetXy(); resetValues(); resetVehicle(); stopPlay(); closeTraceWindow(); resetTrace(); resetLive(); resetAssistant() }
    clear()
    return () => { void leaveSession(id); clear() }
  }, [id, reset])
  const duration = measurement.data?.duration_ns
  useEffect(() => { if (duration) setDuration(duration) }, [duration, setDuration])
  const space = measurement.data?.workspace_id
  useEffect(() => { if (space) choose(space) }, [space]) // for the way back to all files
  const notes = [...(measurement.data?.warnings ?? []), ...(measurement.data?.changed?.notes ?? [])]
  const [quiet, setQuiet] = useHiddenNotes(id, notes)
  const canLog = measurement.data ? measurement.data.frame_count !== null : null
  useEffect(() => { if (canLog !== null) openRecording(id, canLog) }, [id, canLog])
  const restored = useSession(id, channels.data) // after the effects above, which empty the graph
  const file = measurement.data
  useTitle(file?.filename ?? 'Recording')
  useEffect(() => { if (restored && file) keepOpen(file) }, [restored, file?.id]) // not before, or it would get the view of another file
  useDidSignals(id, !!canLog, channels.data)
  useLiveSession(id, restored, live)
  const hasAi = useAi()
  useAssistantSteps(id, hasAi)
  const asked = !!useAnalyses(id).data?.length // others can have asked it something
  useShortcuts()
  // The list can be collapsed with a command, and by dragging its edge.
  const browser = usePanelRef()
  useEffect(() => {
    if (!list) return browser.current?.collapse()
    const width = sizes.list // expanding alone gives it the least width when it was closed from the beginning
    if (browser.current?.isCollapsed()) { browser.current.expand(); browser.current.resize(width) }
  }, [list, browser, canLog])
  // These need more height than a short list.
  const bottomPanel = usePanelRef()
  const tall = bottom !== null && TALL.has(bottom)
  useEffect(() => {
    if (!tall) return
    // A panel that has just opened has no size yet, and asking for it would be an error.
    const frame = requestAnimationFrame(() => { if (bottomPanel.current && bottomPanel.current.getSize().asPercentage < 45) bottomPanel.current.resize(`${sizes.tall}%`) })
    return () => cancelAnimationFrame(frame)
  }, [tall, bottomPanel, canLog])

  const code = useCodeBeside()

  // As much of the panel as there is, with a small graph above it, for example to read a long answer
  const [large, setLarge] = useState(false)
  const usual = useRef(45)
  const enlarge = () => {
    const panel = bottomPanel.current!
    if (large) return panel.resize(`${usual.current}%`)
    usual.current = panel.getSize().asPercentage
    panel.resize('100%')
  }

  // Only read when a panel appears: a panel whose default changes is registered again, which would end the drag that has changed it.
  const before = useMemo(() => ({ list: useLayout.getState().list, width: sizes.list }), [id, code])
  const width = before.list ? before.width : STRIP
  // When the code comes or goes, the panes get the sizes that they had with the same panes before. The list stays as it is now.
  const first = useRef(true)
  useEffect(() => {
    if (first.current) { first.current = false; return }
    const frame = requestAnimationFrame(() => {
      if (!browser.current) return
      if (before.list) { browser.current.expand(); browser.current.resize(before.width) } else browser.current.collapse()
      useLayout.setState({ list: before.list })
    })
    return () => cancelAnimationFrame(frame)
  }, [code])
  const codeWidth = useMemo(() => sizes.code, [id, code])
  const height = useMemo(() => (tall ? `${sizes.tall}%` : canLog ? '40%' : '30%'), [id, tall, canLog, bottom === null])

  const sources = useMemo((): Source[] => [{ recording: null, letter: null, groups: channels.data ?? [] }, ...compared.map((c, i) => ({ recording: c.id, letter: c.letter, groups: others[i]?.data ?? [] }))],
    [channels.data, compared, others])

  if (measurement.error instanceof ApiError && measurement.error.status === 404) return <NoAccess what="this recording" of={{ measurement_id: id }} />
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
  const graph = <GraphWindow measurementId={id} canLog={!!canLog} needsDbc={!!canLog && channels.data?.length === 0} mine={m.mine} />
  const groups = channels.data ?? []
  const vehicle = <VehiclePanel measurementId={id} groups={groups} start={m.start_time_ns} canLog={!!canLog} />
  const shown = compared.findIndex((c) => c.id === listed) // -1: the open recording
  const from = shown < 0 ? channels : others[shown]!
  return (
    <div className="workspace">
      <header className="appbar">
        <IconButton icon="back" label="All files" onClick={() => { location.hash = '#/' }} />
        <FormatBadge format={m.format} />
        <h1 title={[m.archive_path ?? m.filename, ...factsOf(m, !!canLog, length ?? m.duration_ns).map(([name, value]) => `${name}: ${value}`)].join('\n')}>{m.filename}</h1>
        {quiet && notes.length > 0 && <IconButton icon="warning" className="notes" label={`Show the ${notes.length > 1 ? `${notes.length} notes` : 'note'} about this recording`} onClick={() => setQuiet(false)} />}
        {m.changed && <button type="button" className="tag changed" title={`Nobody has recorded this. It was made from ${m.changed.source_name}. Click to see the changes`} onClick={() => useLayout.setState({ changing: 'made' })}>Changed</button>}
        <Facts m={m} canLog={!!canLog} duration={length ?? m.duration_ns} />
        <span className="spacer" />
        <button type="button" className="find" title={hint('palette')} onClick={() => run('palette')}><Icon name="search" /> Find <kbd>Ctrl K</kbd></button>
        <button type="button" title={hint('compare')} onClick={() => run('compare')}><Icon name="compare" /> Compare</button>
        {!live && <LiveMenu m={m} />}
        <DisplayMenu measurementId={id} groups={groups} mine={m.mine} />
        <button type="button" title={hint('export')} disabled={empty} onClick={() => run('export')}><Icon name="download" /> Export</button>
        <button type="button" title={hint('import')} onClick={() => run('import')}><Icon name="upload" /> Import</button>
        {canLog && <IconButton icon="edit" label={hint('change')} onClick={() => run('change')} />}
        <button type="button" title={hint('guide')} onClick={() => run('guide')}><Icon name="guide" /> Guide</button>
        <UploadsButton />
        <IconButton icon="sidebar" className={list ? 'on' : ''} label={hint('list')} aria-pressed={list} onClick={() => run('list')} />
        <IconButton icon="panel" className={bottom ? 'on' : ''} label={hint('panel')} aria-pressed={!!bottom} onClick={() => run('panel')} />
        <IconButton icon="keyboard" label={hint('help')} onClick={() => run('help')} />
        <FeedbackButton compact />
        <ThemeButton />
        <UserMenu />
      </header>
      {live && <LiveBar pointing />}
      {!quiet && notes.length > 0 && (
        <div className="notice warning" role="status">
          <Icon name="warning" /><div>{notes.join(' ')}</div>
          <IconButton icon="close" label="Hide this note" onClick={() => setQuiet(true)} />
        </div>
      )}
      {notice && (
        <div className="notice warning" role="status">
          <Icon name="warning" /><div>{notice}</div>
          <IconButton icon="close" label="Close this message" onClick={() => useLayout.setState({ notice: null })} />
        </div>
      )}
      {m.workspace_id && <CodeWindow key={`code-${id}`} recording={id} workspace={m.workspace_id} groups={groups} mine={m.mine} />}
      {m.workspace_id && <KnownProblems key={id} measurementId={id} workspace={m.workspace_id} groups={groups} mine={m.mine} />}
      <PanelGroup orientation="horizontal" className="body">
        <Panel id="browser" panelRef={browser} defaultSize={width} minSize={190} maxSize="80%" collapsible collapsedSize={STRIP}
          onResize={(size, _id, before) => { if (!before) return; const list = !browser.current!.isCollapsed(); if (list) sizes.list = size.inPixels; useLayout.setState({ list }) }}>
          {!list && (
            <button type="button" className="browser-strip" aria-expanded={false} title={hint('list')} onClick={() => run('list')}>
              <Icon name="right" /><span>Signals</span>
            </button>
          )}
          {/* Only hidden, so that the search and the open groups are still there afterwards. */}
          <div className="browser" hidden={!list}>
            <div className="browser-head">
              <h2>Signals</h2>
              <IconButton icon="back" label={hint('list')} aria-expanded onClick={() => run('list')} />
            </div>
            <Explorer measurementId={id} recording={compared[shown]} groups={from.data} error={from.error?.message} canLog={compared[shown]?.canLog ?? !!canLog} mine={m.mine}>
              <Recordings open={m} listed={listed} list={(listed) => useLayout.setState({ listed })} />
            </Explorer>
          </div>
        </Panel>
        <Separator className="separator vertical" />
        <Panel id="main" minSize={480}>
          <PanelGroup orientation="vertical">
            <Panel id="graph" minSize={GRAPH} onResize={({ inPixels }) => setLarge(inPixels < GRAPH + 2)}>{graph}</Panel>
            {bottom && (
              <>
                <Separator className="separator horizontal" />
                <Panel id="bottom" panelRef={bottomPanel} defaultSize={height} minSize={90}
                  onResize={({ asPercentage }) => { if (tall) sizes.tall = asPercentage }}>
                  <section className="bottom">
                    <div className="tabs">
                      <Tabs canLog={!!canLog} assistant={hasAi || asked} open={bottom} />
                      {bottom === 'trace' && <OutButton />}
                      {isMoving(bottom) && <button type="button" className="toggle" aria-pressed={together} title={hint('together')} onClick={() => run('together')}>Side by side</button>}
                      <IconButton icon={large ? 'small' : 'full'} label={large ? 'Back to the usual size' : 'More room for this panel'} onClick={enlarge} />
                      <IconButton icon="close" label="Close panel" onClick={() => setBottom(null)} />
                    </div>
                    {canLog && <div className="tab-body" hidden={bottom !== 'trace'}>{away ? <TraceIsAway /> : <TracePanel m={m} groups={groups} shown={bottom === 'trace'} />}</div>}
                    {bottom === 'statistics' && <div className="tab-body"><StatisticsPanel measurementId={id} filename={m.filename} /></div>}
                    {bottom === 'events' && <div className="tab-body"><EventsPanel measurementId={id} groups={channels.data} workspace={m.mine ? m.workspace_id : null} /></div>}
                    {bottom === 'bookmarks' && <div className="tab-body"><BookmarksPanel measurementId={id} mine={m.mine} /></div>}
                    {bottom === 'table' && <div className="tab-body"><TablePanel measurementId={id} groups={groups} /></div>}
                    {bottom === 'histogram' && <div className="tab-body"><HistogramPanel measurementId={id} groups={groups} /></div>}
                    {bottom === 'spectrum' && <div className="tab-body"><SpectrumPanel measurementId={id} groups={groups} /></div>}
                    {bottom === 'xy' && <div className="tab-body"><XyPanel measurementId={id} groups={groups} /></div>}
                    {isMoving(bottom) && (
                      <div className="tab-body">
                        {!together ? (bottom === 'vehicle' ? vehicle : <VideoPanel m={m} />) : (
                          <PanelGroup orientation="horizontal">
                            <Panel id="vehicle" minSize={280}>{vehicle}</Panel>
                            <Separator className="separator vertical" />
                            <Panel id="video" minSize={280}><VideoPanel m={m} withCar /></Panel>
                          </PanelGroup>
                        )}
                      </div>
                    )}
                    {canLog && used.bus && <div className="tab-body" hidden={bottom !== 'bus'}><BusPanel measurementId={id} filename={m.filename} groups={groups} mine={m.mine} /></div>}
                    {canLog && used.diagnostics && <div className="tab-body" hidden={bottom !== 'diagnostics'}><DiagnosticsPanel measurementId={id} filename={m.filename} mine={m.mine} /></div>}
                    {bottom === 'assistant' && <div className="tab-body"><AssistantPanel measurementId={id} recording={m} groups={groups} canLog={!!canLog} mine={m.mine} workspace={m.workspace_id} /></div>}
                  </section>
                </Panel>
              </>
            )}
          </PanelGroup>
        </Panel>
        {code && m.workspace_id && (
          <>
            <Separator className="separator vertical" />
            <Panel id="code" defaultSize={codeWidth} minSize={340} onResize={({ inPixels }) => { sizes.code = inPixels }}>
              <CodePane recording={id} workspace={m.workspace_id} groups={groups} mine={m.mine} />
            </Panel>
          </>
        )}
      </PanelGroup>
      {canLog && <TraceWindow title={`Trace of ${m.filename}`}><TracePanel m={m} groups={groups} shown /><Toast /></TraceWindow>}
      <Toast />
      <ShortcutHelp />
      <TimeDialog />
      <Guide recording={{ canLog: !!canLog }} />
      <ExportDialog measurementId={id} filename={m.filename} groups={groups} />
      <VideoDialog />
      {canLog && <ChangesDialog key={`changes-${id}`} m={m} groups={groups} />}
      <CompareDialog measurementId={id} />
      <OpenFilesDialog shown={m} />
      <SearchDialog measurementId={id} groups={groups} />
      <ComputedDialog measurementId={id} groups={groups} mine={m.mine} />
      <WhereUsed of={marking}><BookmarkDialog measurementId={id} mine={m.mine} /></WhereUsed>
      <Palette sources={sources} />
    </div>
  )
}

/** The panels. In a narrow window they scroll, and the open one is always in sight. A side where there are more of them fades out. */
function Tabs({ canLog, assistant, open }: { canLog: boolean; assistant: boolean; open: BottomPanel }) {
  const list = useRef<HTMLDivElement>(null)
  const [more, setMore] = useState({ before: false, after: false })
  const look = () => {
    const { scrollLeft, clientWidth, scrollWidth } = list.current!
    const [before, after] = [scrollLeft > 1, scrollLeft + clientWidth < scrollWidth - 1]
    setMore((x) => (x.before === before && x.after === after ? x : { before, after }))
  }
  useEffect(() => { void list.current!.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest', inline: 'center' }) }, [open])
  useEffect(() => {
    const observer = new ResizeObserver(look)
    observer.observe(list.current!)
    return () => observer.disconnect()
  }, [])
  /** The arrow keys go from tab to tab, and Enter opens one. */
  function keys(e: KeyboardEvent) {
    const all = [...list.current!.querySelectorAll<HTMLElement>('[role=tab]')]
    const at = all.indexOf(e.target as HTMLElement)
    const to = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: all.length - 1 }[e.key]
    if (to === undefined) return
    e.preventDefault()
    e.stopPropagation() // the graph uses these keys too
    all[(to + all.length) % all.length]!.focus()
  }
  const shown = TABS.map((group) => group.filter((t) => (canLog || !t.can) && (t.panel !== 'assistant' || assistant || open === t.panel))).filter((group) => group.length)
  return (
    <div className={`tab-list${more.before ? ' more-before' : ''}${more.after ? ' more-after' : ''}`} role="tablist" aria-label="Panels" ref={list} onScroll={look} onKeyDown={keys} onWheel={(e) => { if (!e.deltaX) list.current!.scrollLeft += e.deltaY }}>
      {shown.map((group) => (
        <div key={group[0]!.panel} className="tab-group" role="presentation">
          {group.map(({ panel, name, icon }) => (
            <button key={panel} type="button" role="tab" aria-selected={open === panel} tabIndex={open === panel ? 0 : -1} onClick={() => useLayout.setState({ bottom: panel })}><Icon name={icon} size={15} />{name}</button>
          ))}
        </div>
      ))}
    </div>
  )
}

/** Tells that something worked that cannot be seen, or that signals are gone and how to get them back. */
function Toast() {
  const toast = useLayout((s) => s.toast)
  const [removed, setRemoved] = useState<Removed | null>(null)
  useEffect(() => useWorkspace.subscribe((s, old) => {
    if (s.removed === old.removed) return
    const last = s.removed.at(-1)
    setRemoved(last?.signals.some((x) => old.signals[x.id] && !s.signals[x.id]) ? last : null)
  }), [])
  useEffect(() => {
    if (!toast) return
    setRemoved(null)
    const timer = setTimeout(() => useLayout.setState({ toast: null }), 3000)
    return () => clearTimeout(timer)
  }, [toast])
  useEffect(() => {
    if (!removed) return
    useLayout.setState({ toast: null })
    const timer = setTimeout(() => setRemoved(null), 6000)
    return () => clearTimeout(timer)
  }, [removed])
  return (
    <div className="toast" role="status">
      {removed ? <span>{removed.signals.length === 1 ? removed.signals[0]!.name : `${removed.signals.length} signals`} removed <button type="button" title={hint('restore')} onClick={() => run('restore')}>Undo</button></span>
        : toast && <span>{toast}</span>}
    </div>
  )
}

const factsOf = (m: Measurement, canLog: boolean, duration: number | null) => ([
  ['Recorded', m.start_time_ns && formatStart(m.start_time_ns, !canLog)],
  ['Length', duration !== null && `${formatSeconds(duration, 1)} s`],
  ['Frames', canLog && formatCount(m.frame_count!)],
  ['Shared by', !m.mine && m.owner],
] as const).filter(([, value]) => value)

/** In a narrow window they are only in the tooltip of the file name. */
const Facts = ({ m, canLog, duration }: { m: Measurement; canLog: boolean; duration: number | null }) => (
  <dl className="facts">{factsOf(m, canLog, duration).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
)
