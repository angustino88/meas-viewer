import { type CSSProperties, type DragEvent, useEffect, useRef, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { Icon } from '../../shared/ui'
import { BookmarkLayer } from '../analysis/BookmarkLayer'
import { EventLayer } from '../analysis/EventLayer'
import { findDragged } from '../workspace/compare'
import { PointerLayer } from '../live/PointerLayer'
import { MembersOnly } from '../membership/Membership'
import { useProbeValues } from '../workspace/data'
import { isResting, lanesInOrder, lockedIn, type Pane, useWorkspace } from '../workspace/store'
import { useAreaZoom } from './area'
import { RIGHT } from './Chart'
import { run, useLayout } from '../workspace/shortcuts'
import { useCodeBeside } from '../code/CodeWindow'
import { axisWidth, legendLayout, tableWidth, textWidth } from './fit'
import { Lane } from './Lane'
import { DRAG_TYPE } from './LegendRow'
import { Overview } from './Overview'
import { Player } from './Player'
import { useMoveByHand } from './moveByHand'
import { longestNumber } from './numbers'
import { usePan } from './pan'
import { ProbeLayer } from './ProbeLayer'
import { SampleTip } from './SampleTip'
import { MOST_AXES, scaleKey } from './scales'
import { drawnIn, zoomLane } from './scaling'
import { StylePanel } from './StylePanel'
import { TimeAxis } from './TimeAxis'
import { Toolbar } from './Toolbar'

const ROW = 24
const SMALLEST = 56
const FOLD = 25 // the line for all lanes with nothing ticked
const MOST_ROWS = 8 // a lane with more signals scrolls its legend
const REST = 0.25 // of the height, at most, for lanes with nothing ticked, when they are listed. The others are below.

export function GraphWindow({ measurementId, canLog, needsDbc, mine }: { measurementId: string; canLog: boolean; needsDbc: boolean; mine: boolean }) {
  const { panes: allPanes, signals, bands, yAxis, show, selected, most } = useWorkspace(useShallow(({ panes, signals, bands, yAxis, show, selected, most }) => ({ panes, signals, bands, yAxis, show, selected, most })))
  const lanesNow = { panes: allPanes, signals, most }, locked = lockedIn(lanesNow)
  const drawnIds = (ids: string[]) => drawnIn({ ...lanesNow, show, selected }, ids)
  // With only the selected signals shown, lanes without one would be empty.
  const ordered = lanesInOrder(lanesNow)
  const possible = show === 'only' && selected.length ? ordered.filter((p) => drawnIds(p.signals).length) : ordered
  const drawn = possible.filter((p) => !isResting(p, lanesNow)) // they stand first
  // Lanes with nothing ticked are one line together, so that the others have the space. It opens to tick them again.
  const [listed, setListed] = useState(false)
  const hidden = possible.slice(drawn.length).flatMap((p) => p.signals)
  const folded = drawn.length > 0 && hidden.length > 0
  const panes = folded && !listed ? drawn : possible
  const active = useWorkspace((s) => s.active)
  useEffect(() => { if (active && hidden.includes(active)) setListed(true) }, [active]) // selected with a key or in the search
  const { add, addMany, move, setVisible } = useWorkspace.getState()
  const probeCount = useWorkspace((s) => s.probeCount)
  const lanes = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const column = useLayout((s) => s.legend)
  const beside = useCodeBeside()
  const letters = useWorkspace((s) => (s.compared.length ? 22 : 0)) // room for them
  const [target, setTarget] = useState<string | null>(null)
  const { values, current } = useProbeValues(measurementId, allPanes.flatMap((p) => p.signals).filter((id) => !locked.has(id)))
  // The names of states can come with the values only, when the file was not read for them before.
  const texts = [...values.values()].flatMap((r) => (r.status === 'ready' ? [r.p1.text, r.p2.text] : [])).map((text) => (text ? textWidth(text) : 0))
  const widest = (id: string) => {
    const { value_table: table, style } = signals[id]!
    const r = values.get(id)
    return table ? tableWidth(table) : textWidth(longestNumber(id, style, r?.status === 'ready' ? [r.p1.value, r.p2.value] : []))
  }
  const longest = Math.max(0, ...texts, ...allPanes.flatMap((p) => p.signals).map(widest))
  const names = Math.max(0, ...allPanes.flatMap((p) => p.signals).map((id) => textWidth(signals[id]!.name) + (signals[id]!.unit ? 6 + textWidth(signals[id]!.unit) : 0)))
  const { legend: narrow, value } = legendLayout(longest, probeCount, column, size.width * (beside ? 0.4 : 0.5), names, beside ? 200 : undefined)
  const legend = narrow + letters

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry!.contentRect // without the scroll bar
      setSize({ width: Math.floor(width), height: Math.floor(height) })
    })
    observer.observe(lanes.current!)
    return () => observer.disconnect()
  }, [])

  // Every lane reserves the same width for Y axes, so one time axis fits all.
  const counts = panes.map((p) => {
    const keys = new Set(drawnIds(p.signals).map((id) => scaleKey(signals[id]!, bands[p.id])))
    const shared = [...keys].filter((key) => !key.startsWith('band:')).length
    return Math.min(shared, MOST_AXES) + (shared < keys.size ? 1 : 0) // stacked signals use one column
  })
  const axes = Math.max(1, ...counts)
  const axis = yAxis ? axisWidth(Math.max(0, ...panes.flatMap((p) => drawnIds(p.signals)).map(widest)), axes) : 0
  const left = legend + axes * axis
  const plot = Math.max(0, size.width - left - RIGHT)

  const rows = panes.map((p) => Math.min(p.signals.length, MOST_ROWS) * ROW)
  const rest = rows.slice(drawn.length).reduce((sum, height) => sum + height + 1, folded ? FOLD : 0)
  const room = size.height - Math.min(rest, Math.floor(size.height * REST))
  const total = drawn.reduce((sum, p) => sum + p.weight, 0)
  const heights = panes.map((p, i) => (i < drawn.length ? Math.max(SMALLEST, rows[i]! + 4, Math.floor((room * p.weight) / total)) : rows[i]! + 1))

  useNavigation(lanes, left, plot)
  useAreaZoom(lanes, left, plot)
  usePan(lanes, plot)
  useMoveByHand(lanes, plot)

  function onDrop(e: DragEvent, paneId: string | null) {
    const data = e.dataTransfer.getData(DRAG_TYPE)
    setTarget(null)
    if (!data) return
    e.preventDefault()
    e.stopPropagation()
    const ids = new Set<string>(JSON.parse(data))
    const added = findDragged(ids, measurementId).filter(({ signal }) => !signals[signal.id])
    if (added.length === 1) add(added[0]!.signal, added[0]!.group, paneId ?? undefined, added[0]!.recording)
    else if (added.length) addMany(added, paneId ?? undefined)
    else move([...ids], paneId)
  }
  const dropTarget = (paneId: string | null) => ({
    onDragOver: (e: DragEvent) => {
      if (!e.dataTransfer.types.includes(DRAG_TYPE)) return
      e.preventDefault()
      e.stopPropagation()
      setTarget(paneId ?? 'new')
    },
    onDragLeave: () => setTarget(null),
    onDrop: (e: DragEvent) => onDrop(e, paneId),
  })

  function resizeLegend(e: React.PointerEvent<HTMLDivElement>) {
    const element = e.currentTarget
    element.setPointerCapture(e.pointerId)
    const move = (m: PointerEvent) => useLayout.setState({ legend: Math.min(Math.max(narrow + m.clientX - e.clientX, 200), Math.max(620, size.width * 0.6)) })
    element.addEventListener('pointermove', move)
    element.addEventListener('pointerup', () => element.removeEventListener('pointermove', move), { once: true })
  }

  const lane = (pane: Pane, i: number) => (
    <Lane key={pane.id} measurementId={measurementId} pane={pane} height={heights[i]!} legend={legend} plot={plot} axes={axes} axis={axis}
      above={drawn[i - 1]?.id} below={drawn[i + 1]?.id} resting={i >= drawn.length} note={!drawn.length && i === 0} values={values} current={current} dropping={target === pane.id} drop={dropTarget(pane.id)} />
  )

  const empty = allPanes.length === 0
  return (
    <section className="graph" aria-label="Graph">
      <Toolbar />
      {locked.size > 0 && (
        <MembersOnly about="signals"><b>{locked.size} {locked.size === 1 ? 'signal is' : 'signals are'} locked.</b> Visitors see the first {most} signals of a graph.</MembersOnly>
      )}
      <div className="graph-stage" data-probes={probeCount} style={{ '--value': `${value}px` } as CSSProperties}>
        <div className="graph-head">
          <div className="legend-head" style={{ width: legend }}>
            <AllVisible ids={allPanes.flatMap((p) => p.signals).filter((id) => !locked.has(id))} shown={(id) => signals[id]!.visible} set={setVisible} />
            <span>Signal</span>{probeCount > 0 && <span>P1</span>}{probeCount === 2 && <><span>P2</span><span>P2 − P1</span></>}
          </div>
        </div>
        <div className="lanes" ref={lanes}>
          {size.width > 0 && panes.slice(0, drawn.length).map(lane)}
          {folded && (
            <button type="button" className="folded" style={{ height: FOLD }} aria-expanded={listed} onClick={() => setListed(!listed)}
              title={listed ? 'Give their space to the other signals' : 'List them, to tick them again'}>
              <Icon name={listed ? 'down' : 'right'} size={13} />{hidden.length} {hidden.length === 1 ? 'signal' : 'signals'} not shown
            </button>
          )}
          {size.width > 0 && panes.slice(drawn.length).map((pane, i) => lane(pane, drawn.length + i))}
          {empty && (
            <div className={`graph-empty ${target === 'new' ? 'dropping' : ''}`} {...dropTarget(null)}>
              <strong>Pick a signal to draw it</strong>
              <span>
                {needsDbc ? 'Attach a DBC or ARXML file first. Then the signals are in the list on the left.' : `Double-click it in the list on the left. Select several with Ctrl or Shift, and drag them here.${canLog ? ' The trace and the bus health can draw signals too.' : ''}`}
              </span>
              <span className="graph-empty-links">
                <button type="button" onClick={() => run('import')}><Icon name="upload" /> Import a signal list</button>
                <button type="button" onClick={() => run('guide')}><Icon name="guide" /> Show the guide</button>
              </span>
            </div>
          )}
        </div>
        {!empty && (
          <>
            <EventLayer left={left} width={plot} />
            <BookmarkLayer measurementId={measurementId} left={left} width={plot} />
            <PointerLayer left={left} width={plot} />
            <ProbeLayer left={left} width={plot} />
            <div className="legend-resize" style={{ left: legend - 3 }} onPointerDown={resizeLegend} title="Drag to change the width" />
            <div className={`new-lane ${target === 'new' ? 'dropping' : ''}`} {...dropTarget(null)}>
              <TimeAxis left={left} width={plot} />
              {target === 'new' && <span>Drop here for a new lane</span>}
            </div>
          </>
        )}
      </div>
      <SampleTip values={values} current={current} />
      <StylePanel mine={mine} />
      {!empty && <Overview measurementId={measurementId} left={left} width={plot} />}
      <Player />
    </section>
  )
}

/** Shows or hides all signals. Half ticked when only some are shown. */
function AllVisible({ ids, shown, set }: { ids: string[]; shown: (id: string) => boolean; set: (ids: string[], visible: boolean) => void }) {
  const box = useRef<HTMLInputElement>(null)
  const count = ids.filter(shown).length
  useEffect(() => { box.current!.indeterminate = count > 0 && count < ids.length })
  return (
    <input ref={box} type="checkbox" disabled={!ids.length} checked={ids.length > 0 && count === ids.length} aria-label="Show all signals"
      title={count === ids.length ? 'Hide all signals' : 'Show all signals'} onChange={() => { set(ids, count < ids.length); box.current!.blur() }} />
  )
}

/** Over the curves: wheel zooms the time, Shift+wheel, Shift+drag and the middle button move it. */
function useNavigation(area: React.RefObject<HTMLDivElement | null>, left: number, width: number) {
  const geometry = useRef({ left, width })
  geometry.current = { left, width }
  useEffect(() => {
    const element = area.current!
    const position = (e: MouseEvent) => e.clientX - element.getBoundingClientRect().left - geometry.current.left

    function wheel(e: WheelEvent) {
      const x = position(e)
      const s = useWorkspace.getState()
      if (x < 0 || !s.view) return // over the legend the wheel scrolls the lanes
      e.preventDefault()
      const span = s.view.end - s.view.start
      if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
        const shift = (span * (e.deltaX || e.deltaY)) / 1000
        s.setView({ start: s.view.start + shift, end: s.view.end + shift })
      } else if (s.axisMode === 'y') {
        const lane = (e.target as HTMLElement).closest<HTMLElement>('.lane')
        if (!lane) return
        const box = lane.getBoundingClientRect()
        zoomLane(lane.dataset.pane!, Math.exp(Math.max(-100, Math.min(100, e.deltaY)) / 400), (e.clientY - box.top) / box.height)
      } else {
        const at = s.view.start + (x / geometry.current.width) * span
        s.zoom(Math.exp(Math.max(-100, Math.min(100, e.deltaY)) / 400), at)
      }
    }
    function down(e: PointerEvent) {
      if (!(e.button === 1 || (e.button === 0 && e.shiftKey)) || position(e) < 0) return
      const view = useWorkspace.getState().view
      if (!view) return
      e.preventDefault()
      const perPixel = (view.end - view.start) / geometry.current.width
      element.setPointerCapture(e.pointerId)
      const move = (m: PointerEvent) => {
        const shift = (e.clientX - m.clientX) * perPixel
        useWorkspace.getState().setView({ start: view.start + shift, end: view.end + shift })
      }
      const end = () => element.removeEventListener('pointermove', move)
      element.addEventListener('pointermove', move)
      element.addEventListener('pointerup', end, { once: true })
      element.addEventListener('pointercancel', end, { once: true })
    }
    element.addEventListener('wheel', wheel, { passive: false })
    element.addEventListener('pointerdown', down)
    return () => {
      element.removeEventListener('wheel', wheel)
      element.removeEventListener('pointerdown', down)
    }
  }, [area])
}
