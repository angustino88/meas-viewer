import { skipToken, useMutation, useQuery } from '@tanstack/react-query'
import { type FormEvent, useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { Measurement } from '../../api/types'
import { formatSeconds, formatStart, parseSeconds } from '../../shared/format'
import { Dialog, FormatBadge, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { origin } from '../files/archive'
import { filterFiles, isFiltered, NO_FILTER, noFile } from '../files/filter'
import { FilterBar } from '../files/FilterBar'
import { sortFiles, USUAL } from '../files/sort'
import { also, spaceOf, useSpaces } from '../spaces/spaces'
import { moveByHand, useByHand } from '../graph/moveByHand'
import { addBeside, drawSame, findPlace, isCanLog, namesOf, readBegin, realOffset, sameStart } from './compare'
import { hint, run, useLayout } from './shortcuts'
import { type Compared, LETTERS, useWorkspace } from './store'

/** The other files that this person can open and that fit the search and the filters of `bar`. Those of the same workspace come first. */
export function useOtherRecordings(measurementId: string, search: string, taken: (m: Measurement) => boolean) {
  const list = useQuery({ queryKey: ['measurements'], queryFn: () => api.measurements(also()) })
  const spaces = useSpaces()
  const here = spaceOf(measurementId)
  const [filter, setFilter] = useState(NO_FILTER)
  const [sorting, setSorting] = useState(USUAL)
  const others = list.data?.filter((m) => m.status === 'READY' && m.id !== measurementId && !taken(m))
  const placeOf = (m: Measurement) => (m.workspace_id === here ? null : spaces.data?.find((w) => w.id === m.workspace_id)?.name ?? m.owner)
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  const fitting = others && filterFiles(others, filter).filter((m) => words.every((w) => `${m.filename} ${m.archive_path ?? ''}`.toLowerCase().includes(w)))
  const found = fitting && sortFiles(fitting, sorting).sort((a, b) => Number(b.workspace_id === here) - Number(a.workspace_id === here))
  const bar = others && others.length > 1 && <FilterBar files={others} found={found!.length} {...{ filter, setFilter, sorting, setSorting }} />
  return { list, others, found, placeOf, bar, none: noFile(search, isFiltered(filter)) }
}

export const FileFacts = ({ m, place }: { m: Measurement; place: string | null }) => (
  <>
    <FormatBadge format={m.format} />
    <span className="name" title={m.archive_path ?? m.filename}>{m.filename}{m.archive_path && <span className="muted small"> {origin(m)}</span>}{place && <span className="tag shared">{place}</span>}</span>
    <span className="muted small">{m.start_time_ns && formatStart(m.start_time_ns, !isCanLog(m))}</span>
    <span className="muted small length">{m.duration_ns !== null && `${formatSeconds(m.duration_ns, 1)} s`}</span>
  </>
)

/** Chooses another recording to draw in the same graph. Who wants to change between files instead finds the way to the tabs here. */
export function CompareDialog({ measurementId }: { measurementId: string }) {
  const open = useLayout((s) => s.comparing)
  const close = () => useLayout.setState({ comparing: false })
  return (
    <Dialog title="Compare with another recording" open={open} onClose={close} className="compare-dialog">
      <p>Its signals come into this window, on the same time axis, and the assistant can read them too. Use it to compare drives, or for the bus log and the measurement file of one drive.</p>
      <Choose measurementId={measurementId} done={close} />
      <p className="instead">To switch between files instead: <button type="button" className="link" title={hint('openFiles')} onClick={() => { close(); run('openFiles') }}>Open as tabs</button></p>
    </Dialog>
  )
}

function Choose({ measurementId, done }: { measurementId: string; done: () => void }) {
  const compared = useWorkspace((s) => s.compared)
  const empty = useWorkspace((s) => !s.panes.length)
  const [search, setSearch] = useState('')
  const [same, setSame] = useState(true)
  const { list, others, found, placeOf, bar, none } = useOtherRecordings(measurementId, search, (m) => compared.some((c) => c.id === m.id))
  const add = useMutation({
    mutationFn: (m: Measurement) => addBeside(measurementId, [m.id]),
    onSuccess: (_, m) => {
      const drawn = same && !empty ? drawSame(measurementId, m.id) : null
      if (drawn === 0) useLayout.setState({ notice: `${m.filename} has none of the signals in the graph. Its own signals are in the list on the left.` })
      useLayout.setState({ list: true, listed: m.id })
      done()
    },
  })

  if (compared.length >= LETTERS.length) return <p>You can compare {LETTERS.length + 1} recordings at once. Remove one in the signal list first.</p>
  return (
    <div className="compare-list">
      <label className="search"><Icon name="search" /><input type="search" placeholder="Search files" aria-label="Search files" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
      {bar}
      {list.error && <Notice tone="error">{list.error.message}</Notice>}
      {add.error && <Notice tone="error">{add.error.message}</Notice>}
      {!list.data && !list.error && <Spinner label="Loading files" />}
      <ul>
        {found?.map((m) => (
          <li key={m.id}>
            <button type="button" disabled={add.isPending} onClick={() => add.mutate(m)}>
              <FileFacts m={m} place={placeOf(m)} />
            </button>
          </li>
        ))}
      </ul>
      {found?.length === 0 && <p className="empty">{others!.length ? none : 'There is no other recording yet. Upload one on the page with all files.'}</p>}
      <footer>
        {empty ? <span className="muted small">Draw signals first, and they are taken from the other recording too.</span>
          : <label className="inline"><input type="checkbox" checked={same} onChange={(e) => setSame(e.target.checked)} /> Draw the signals of the graph from it too</label>}
        {add.isPending && <Spinner label="Opening" />}
      </footer>
    </div>
  )
}

/** The recordings of the graph, above the list of their signals. The one with a click is listed below. */
export function Recordings({ open, listed, list }: { open: Measurement; listed: string | null; list: (id: string | null) => void }) {
  const compared = useWorkspace((s) => s.compared)
  if (!compared.length) return null
  const chosen = compared.find((c) => c.id === listed)
  return (
    <div className="recordings">
      <div role="radiogroup" aria-label="Recording whose signals are listed">
        <button type="button" role="radio" aria-checked={!chosen} onClick={() => list(null)} title={`${open.filename}\nThe open recording. All times are its times.`}><b className="letter">A</b><span className="name">{open.filename}</span></button>
        {compared.map((c) => (
          <div key={c.id}>
            <button type="button" role="radio" aria-checked={c === chosen} onClick={() => list(c.id)} title={c.filename}><b className="letter">{c.letter}</b><span className="name">{c.filename}</span></button>
            <IconButton icon="close" label={`Remove ${c.filename} from the graph`} onClick={() => useWorkspace.getState().uncompare(c.id)} />
          </div>
        ))}
      </div>
      {chosen && <Position key={chosen.id} open={open} recording={chosen} />}
    </div>
  )
}

/** Moves a recording in time, until the same thing happens at the same time. */
function Position({ open, recording: r }: { open: Measurement; recording: Compared }) {
  const { shift } = useWorkspace.getState()
  const two = useWorkspace((s) => s.probeCount === 2)
  const [text, setText] = useState(formatSeconds(r.offset))
  const [note, setNote] = useState<string | null>(null)
  const byHand = useByHand((s) => s.recording === r.id)
  const by = useByHand((s) => (s.recording === r.id ? s.by : 0))
  const [before, setBefore] = useState<number | null>(null) // where it was before it was moved automatically
  const now = r.offset + by
  useEffect(() => { setText(formatSeconds(now)); setNote(null) }, [now])
  useEffect(() => () => moveByHand(null), [])
  const { data: first } = useQuery<number>({ queryKey: ['begin', open.id], queryFn: skipToken, staleTime: Infinity })
  useEffect(() => { readBegin(open.id).catch(() => {}) }, [open.id])
  const mine = { start_time_ns: open.start_time_ns, canLog: isCanLog(open), duration: open.duration_ns, first }
  const real = realOffset(mine, r)
  const start = sameStart(mine, r)
  const automatic = useMutation({
    mutationFn: () => findPlace(open.id, r.id),
    onSuccess: (found) => {
      if (!useWorkspace.getState().compared.some((c) => c.id === r.id)) return
      setBefore(r.offset)
      shift(r.id, found.offset_ns)
    },
  })
  const place = automatic.data
  const fitting = place && !by && place.offset_ns === r.offset ? place : null // not moved since
  const clocks = isCanLog(open) === r.canLog ? '' : '. They come from the clocks of two devices, so check it with an event'
  function commit(e?: FormEvent) {
    e?.preventDefault()
    if (text === formatSeconds(now)) return // a date in ns has more digits than a number can hold
    const offset = parseSeconds(text, true)
    if (offset === null) setText(formatSeconds(r.offset))
    else if (offset !== r.offset) shift(r.id, offset)
  }
  function nudge(by: -1 | 1) {
    const { view } = useWorkspace.getState()
    if (view) shift(r.id, r.offset + by * Math.max(Math.round((view.end - view.start) / 500), 1))
  }
  function bringTogether() {
    const { probes } = useWorkspace.getState()
    if (probes) shift(r.id, r.offset + probes.p1 - probes.p2)
  }
  function draw() {
    const { measurementId } = useLayout.getState()
    if (!drawSame(measurementId, r.id)) setNote('There is no other signal with the same name.')
  }
  return (
    <form className="position" onSubmit={commit}>
      <label className="inline" title="Arrow up and down move it by a small part of the visible time">Move {r.letter} by
        <input value={text} aria-label={`Seconds by which ${r.letter} is moved`} onChange={(e) => setText(e.target.value)} onBlur={() => commit()}
          onKeyDown={(e) => { if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); nudge(e.key === 'ArrowUp' ? 1 : -1) } }} /> s
      </label>
      <div>
        <button type="button" disabled={automatic.isPending} title="Finds the place where the signals that are in both files fit together, wherever their clocks begin. Signals with other names count when they are drawn in one lane with one of A" onClick={() => automatic.mutate()}>Automatic</button>
        <button type="button" className="toggle" aria-pressed={byHand} title={`Then drag the curves of ${r.letter} sideways in the graph with the left button. Esc or another click ends it`} onClick={() => moveByHand(byHand ? null : r.id)}>By hand</button>
      </div>
      <div>
        <button type="button" disabled={r.offset === start} title="The first samples of both recordings are at the same time" onClick={() => shift(r.id, start)}>Same start</button>
        <button type="button" disabled={typeof real === 'string' || real === r.offset} title={typeof real === 'string' ? real : `As far apart as they were recorded${clocks}`} onClick={() => shift(r.id, real as number)}>Real time</button>
        <button type="button" disabled={!two} title={`${two ? '' : 'Switch on two probes first. '}Put P1 on an event in A and P2 on the same event in ${r.letter}. Then use this function to align them.`} onClick={bringTogether}>P2 to P1</button>
      </div>
      {automatic.isPending && <Spinner label="Searching for the matching position of the signals" />}
      {automatic.error && <p className="error-text small" role="alert">{automatic.error.message}</p>}
      {fitting && fitting.signals.length > 0 && <p className="muted small" role="status">{namesOf(fitting)} {fitting.signals.length > 1 ? 'fit' : 'fits'} here to {Math.floor(fitting.signals[0]!.fit * 1000) / 10}%.{before !== null && before !== r.offset && <> <button type="button" className="link" onClick={() => shift(r.id, before)}>Move back</button></>}</p>}
      {byHand && <p className="muted small" role="status">Drag the curves of {r.letter} sideways in the graph.</p>}
      <button type="button" onClick={draw}>Draw the same signals as A</button>
      {note && <p className="muted small" role="status">{note}</p>}
    </form>
  )
}
