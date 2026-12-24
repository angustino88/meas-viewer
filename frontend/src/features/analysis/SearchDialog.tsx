import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { Group, MatchedSignal, Measurement, SignalInfo } from '../../api/types'
import { download } from '../../shared/download'
import { formatCount, formatLength, formatSeconds, formatStart } from '../../shared/format'
import { Dialog, FormatBadge, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { also as alsoSpace, spaceOf, useSpaces } from '../spaces/spaces'
import { isCanLog, readGroups, signalsOf } from '../workspace/compare'
import { AiWhere } from './AiWhere'
import { askAi, missedOf, type Said, sameSignal, suggestedBy, useAi, withAi } from './ai'
import { useEvents } from './events'
import {
  type Answer, answerAll, type Ask, asksOf, describe, hasPattern, hitsCsv, type Measured, notesOf, openHit, parseSaved, type Question, questionFrom, recordingsCsv, type Row, showNumber,
  startSearch, stopSearch, toSaved, useSearch, type Wanted, wantedOf,
} from './manySearch'
import { type Column, RowList } from './RowList'
import { SignalPicker } from './SignalPicker'
import { useSorted } from './sorting'

/** The search of Events in many recordings: choosing them, naming their signals, and the results. */
export function SearchDialog({ measurementId, groups }: { measurementId: string; groups: Group[] }) {
  const open = useSearch((s) => s.open)
  const view = useSearch((s) => s.view)
  const title = { setup: 'Search in other recordings', questions: 'Which signals are the same?', results: 'Results' }[view]
  return (
    <Dialog title={title} open={open} onClose={() => useSearch.setState({ open: false })} className="search-dialog">
      {view === 'setup' ? <Setup measurementId={measurementId} groups={groups} /> : view === 'questions' ? <Questions /> : <Results />}
    </Dialog>
  )
}

const MOST = 'searchMost'
const plural = (n: number, what: string) => `${formatCount(n)} ${what}${n === 1 ? '' : 's'}`

function Setup({ measurementId, groups }: { measurementId: string; groups: Group[] }) {
  const { draft } = useEvents()
  const before = useSearch.getState()
  const list = useQuery({ queryKey: ['measurements'], queryFn: () => api.measurements(alsoSpace()) })
  const [text, setText] = useState('')
  const [ticked, setTicked] = useState(() => new Set(before.rows.length ? before.rows.map((r) => r.id) : [measurementId]))
  const [also, setAlso] = useState<Wanted[]>(() => before.question?.also.map((i) => before.question!.signals[i]!) ?? [])
  const [most, setMost] = useState(() => localStorage.getItem(MOST) ?? '20')
  const spaces = useSpaces()
  const here = spaceOf(measurementId)
  const all = list.data?.filter((m) => m.format !== 'zip' && m.status === 'READY').sort((a, b) => Number(b.workspace_id === here) - Number(a.workspace_id === here)) ?? []
  const placeOf = (m: Measurement) => (m.workspace_id === here ? null : spaces.data?.find((w) => w.id === m.workspace_id)?.name ?? m.owner)
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  const shown = all.filter((m) => words.every((w) => `${m.filename} ${m.archive_path ?? ''} ${placeOf(m) ?? ''}`.toLowerCase().includes(w)))
  const chosen = all.filter((m) => ticked.has(m.id))
  const limit = Number(most)
  const question = questionFrom(draft, groups, also, limit)
  const problem = typeof question === 'string' ? question : !Number.isInteger(limit) || limit < 1 || limit > 1000 ? 'List between 1 and 1000 hits of each recording.' : null
  const tick = (ids: string[], on: boolean) => setTicked((old) => { const now = new Set(old); for (const id of ids) if (on) now.add(id); else now.delete(id); return now })
  function submit(e: FormEvent) {
    e.preventDefault()
    if (typeof question === 'string' || problem || !chosen.length) return
    localStorage.setItem(MOST, String(limit))
    useSearch.setState({ name: '' })
    startSearch(question, chosen)
  }
  return (
    <form className="search-setup" onSubmit={submit}>
      <p>{typeof question === 'string' ? <span className="error-text">First write the conditions in Events. {question}</span> : <>Find where <b>{describe(question)}</b></>}</p>
      <div className="messages-tools">
        <label className="search"><Icon name="search" /><input type="search" placeholder="Search files" aria-label="Search files" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') e.preventDefault() }} /></label>
        <button type="button" onClick={() => tick(shown.map((m) => m.id), true)}>{words.length ? 'Tick these' : 'Tick all'}</button>
        <button type="button" onClick={() => tick(shown.map((m) => m.id), false)}>{words.length ? 'Untick these' : 'Untick all'}</button>
      </div>
      {list.error && <Notice tone="error">{list.error.message}</Notice>}
      <div className="messages-list">
        <table className="data-table">
          <thead><tr><th><span className="sr-only">Searched</span></th><th>Recording</th><th>Recorded</th><th className="right">Length</th></tr></thead>
          <tbody>{shown.map((m) => <Recording key={m.id} m={m} place={placeOf(m)} here={m.id === measurementId} ticked={ticked.has(m.id)} tick={(on) => tick([m.id], on)} />)}</tbody>
        </table>
        {!list.data && !list.error && <Spinner label="Loading files" />}
        {list.data && !shown.length && <p className="empty">No file matches “{text}”.</p>}
      </div>
      <div className="search-options">
        <span>Also show</span>
        <div className="chips">
          {also.map((w) => <span key={`${w.name} ${w.group} ${w.source}`} className="chip">{w.name}<IconButton icon="close" label={`Do not show ${w.name}`} onClick={() => setAlso(also.filter((x) => x !== w))} /></span>)}
          <SignalPicker groups={groups} value={null} onPick={(signal) => { const w = wantedOf(signal, groups); if (also.length < 20 && !also.some((x) => x.name === w.name && x.group === w.group && x.source === w.source)) setAlso([...also, w]) }} />
        </div>
        <span>List</span>
        <label className="inline">up to <input inputMode="numeric" className="least" aria-label="Most hits of each recording" value={most} onChange={(e) => setMost(e.target.value)} /> hits of each recording. All of them are counted.</label>
      </div>
      <Saved />
      <footer>
        <span className="muted small" role="status">{problem ?? (chosen.length ? plural(chosen.length, 'recording') : 'Tick at least one recording')}</span>
        <button type="submit" className="primary" disabled={!!problem || !chosen.length}>Search</button>
      </footer>
    </form>
  )
}

const Recording = ({ m, place, here, ticked, tick }: { m: Measurement; place: string | null; here: boolean; ticked: boolean; tick: (on: boolean) => void }) => (
  <tr onClick={() => tick(!ticked)}>
    <td><input type="checkbox" aria-label={m.filename} checked={ticked} onChange={(e) => tick(e.target.checked)} onClick={(e) => e.stopPropagation()} /></td>
    <td title={m.archive_path ?? m.filename}><span className="file"><FormatBadge format={m.format} /> {m.filename}{here && <span className="muted"> open now</span>}{place && <span className="tag shared">{place}</span>}</span></td>
    <td className="number">{m.start_time_ns && formatStart(m.start_time_ns, !isCanLog(m))}</td>
    <td className="right number">{m.duration_ns !== null && `${formatSeconds(m.duration_ns, 1)} s`}</td>
  </tr>
)

/** Searches with their results, and the names that were chosen for the signals. */
function Saved() {
  const client = useQueryClient()
  const searches = useQuery({ queryKey: ['searches'], queryFn: api.searches })
  const links = useQuery({ queryKey: ['signal-links'], queryFn: api.signalLinks, staleTime: 0 })
  const open = useMutation({
    mutationFn: async (id: string) => {
      const saved = await api.search(id)
      const content = parseSaved(saved.content)
      if (!content) throw new Error('This search was saved by a newer version and cannot be opened.')
      stopSearch()
      useSearch.setState({ ...content, name: saved.name, view: 'results', selected: content.rows.find((r) => r.total)?.id ?? null })
    },
  })
  const remove = useMutation({ mutationFn: api.removeSearch, onSettled: () => client.invalidateQueries({ queryKey: ['searches'] }) })
  const forget = useMutation({ mutationFn: api.removeSignalLink, onSettled: () => client.invalidateQueries({ queryKey: ['signal-links'] }) })
  const error = searches.error ?? links.error ?? open.error ?? remove.error ?? forget.error
  return (
    <>
      {!!searches.data?.length && (
        <details>
          <summary>Saved searches ({searches.data.length})</summary>
          <ul>{searches.data.map((x) => (
            <li key={x.id}>
              <button type="button" disabled={open.isPending} onClick={() => open.mutate(x.id)}>{x.name}</button>
              <span className="muted small">{new Date(x.updated_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })}</span>
              <IconButton icon="trash" label={`Delete the search ${x.name}`} onClick={() => { if (confirm(`Delete the search “${x.name}” and its results?`)) remove.mutate(x.id) }} />
            </li>
          ))}</ul>
        </details>
      )}
      {!!links.data?.length && (
        <details>
          <summary>Remembered names ({links.data.length})</summary>
          <ul>{links.data.map((x) => (
            <li key={x.id}>
              <span><b>{x.name}</b> <span className="muted">{x.group}</span> is <b>{x.other_name}</b> <span className="muted">{x.other_group}</span>{Object.entries(x.states).map(([a, b]) => `, “${a}” is “${b}”`).join('')}</span>
              <IconButton icon="trash" label={`Forget that ${x.name} is ${x.other_name}`} onClick={() => forget.mutate(x.id)} />
            </li>
          ))}</ul>
        </details>
      )}
      {error && <p className="error-text" role="alert">{error.message}</p>}
    </>
  )
}

/** What the user has chosen for one question. `null`: nothing yet. */
type Choice = { signal: Pick<MatchedSignal, 'name' | 'group' | 'source' | 'unit' | 'value_table'>; states: Record<string, string> } | 'without' | null

const suggested = (x: MatchedSignal): Choice => ({ signal: x, states: Object.fromEntries(Object.entries(x.states).flatMap(([text, s]) => (s.text ? [[text, s.text]] : []))) })

function Questions() {
  const { rows, question } = useSearch()
  const unaided = useMemo(() => asksOf(rows), [rows])
  const [said, setSaid] = useState<Record<string, Said>>({})
  const asks = useMemo(() => unaided.map((ask) => withAi(ask, said[ask.key])), [unaided, said])
  const hasAi = useAi()
  const ai = useMutation({ mutationFn: () => askAi(unaided, question!, (more) => setSaid((s) => ({ ...s, ...more }))) })
  const [choices, setChoices] = useState<Record<string, Choice>>({})
  const client = useQueryClient()
  const use = useMutation({
    mutationFn: () => answerAll(asks.map((ask) => {
      const answer = answerOf(choiceFor(ask))
      return { ask, answer: answer && { ...answer, by: suggestedBy(unaided.find((x) => x.key === ask.key), said[ask.key], answer) } }
    })),
    onSettled: () => client.invalidateQueries({ queryKey: ['signal-links'] }),
  })
  const choiceFor = (ask: Ask): Choice => {
    if (ask.key in choices) return choices[ask.key]!
    const [first] = ask.suggestions
    if (first && (ask.likely || first.name === question!.signals[ask.signal]!.name)) return suggested(first)
    // Without a signal of the conditions nothing can be found, but one that is only shown can be missing.
    return !first && !question!.conditions.some((c) => c.signal === ask.signal) ? 'without' : null
  }
  const answerOf = (c: Choice): Answer => (c === null || c === 'without' ? null : { name: c.signal.name, group: c.signal.group, source: c.signal.source, states: c.states })
  const needed = (ask: Ask, c: Choice) => (c === null || c === 'without' || !c.signal.value_table ? [] : textsOf(question!, ask.signal))
  const open = asks.filter((ask) => { const c = choiceFor(ask); return c === null || needed(ask, c).some((t) => !(c as Exclude<Choice, string | null>).states[t]) }).length
  if (!asks.length) return <Spinner label="Searching" />
  return (
    <div className="search-questions">
      <p>Some recordings have other names for these signals. Please check them. Your answer is remembered for the next time, and suggested to the others in the workspace of the recording if you can edit it.</p>
      {hasAi && (
        <div className="ask-ai">
          <button type="button" title="The names, messages, units, comments and states of the signals are sent to the AI of this server, but no samples" disabled={ai.isPending} onClick={() => ai.mutate()}>Ask the AI</button>
          <AiWhere disabled={ai.isPending} />
          {ai.isPending ? <Spinner label="The AI looks for these signals. This can take a minute" /> : ai.error ? <span className="error-text" role="alert">{ai.error.message}</span> : <span className="muted small">It can also find names that have nothing in common, and it can be wrong.</span>}
        </div>
      )}
      <div className="question-list">
        {asks.map((ask) => {
          const c = choiceFor(ask)
          return <OneQuestion key={ask.key} ask={ask} wanted={question!.signals[ask.signal]!} said={said[ask.key]} choice={c} texts={needed(ask, c)} choose={(to) => setChoices({ ...choices, [ask.key]: to })} />
        })}
      </div>
      {use.error && <p className="error-text" role="alert">{use.error.message}</p>}
      <footer>
        <button type="button" onClick={() => useSearch.setState({ view: 'results' })}>Results so far</button>
        <span className="muted small" role="status">{open ? `${plural(open, 'question')} open` : ''}</span>
        <button type="button" className="primary" disabled={!!open || use.isPending} onClick={() => use.mutate()}>Use and go on</button>
      </footer>
    </div>
  )
}

const textsOf = (q: Question, signal: number) => [...new Set(q.conditions.flatMap((c) => (c.signal === signal && (c.operator === '=' || c.operator === '!=') ? q.signals[signal]!.texts?.[String(c.value)] ?? [] : [])))]

function OneQuestion({ ask, wanted, said, choice, texts, choose }: { ask: Ask; wanted: Wanted; said?: Said; choice: Choice; texts: string[]; choose: (to: Choice) => void }) {
  const [wantsOther, setWantsOther] = useState<boolean | null>(null) // null: nothing was chosen here yet
  const picking = wantsOther ?? (!ask.suggestions.length && choice === null)
  const first = ask.rows[0]!
  const groups = useQuery({ queryKey: ['channels', first.id], queryFn: () => readGroups(first.id), enabled: picking, staleTime: Infinity })
  const chosen = choice === null || choice === 'without' ? null : choice
  const at = chosen ? ask.suggestions.findIndex((x) => sameSignal(x, chosen.signal)) : -1
  const files = ask.rows.slice(0, 3).map((r) => r.filename).join(', ') + (ask.rows.length > 3 ? ` and ${ask.rows.length - 3} more` : '')
  function pick(signal: SignalInfo) {
    const group = signalsOf(groups.data ?? []).get(signal.id)?.group
    choose({ signal: { ...signal, group: group?.name ?? '', source: group?.source ?? '' }, states: {} })
  }
  const byAi = (x: MatchedSignal) => said?.found.find((y) => sameSignal(x, y))
  const fromAi = choice === null ? said?.found[0] : !picking && at >= 0 ? byAi(ask.suggestions[at]!) : undefined
  const people = !picking && at >= 0 ? ask.suggestions[at]!.people : undefined
  const several = new Set(ask.suggestions.map((x) => x.source)).size > 1
  return (
    <fieldset className="question">
      <legend><b>{wanted.name}</b> {wanted.unit && `(${wanted.unit}) `}<span className="muted">in {files}</span></legend>
      <div className="answer">
        <span>is</span>
        <select aria-label={`${wanted.name} in ${files}`} value={picking ? 'other' : choice === 'without' ? 'without' : at < 0 ? '' : at}
          onChange={(e) => {
            const v = e.target.value
            setWantsOther(v === 'other')
            choose(v === 'without' ? 'without' : v === 'other' ? null : suggested(ask.suggestions[Number(v)]!))
          }}>
          <option value="" disabled>Choose a signal</option>
          {ask.suggestions.map((x, i) => <option key={i} value={i}>{x.name}{x.unit && ` (${x.unit})`} · {x.group}{several && ` · ${x.source}`}{x.people ? ' · confirmed before' : byAi(x) && ' · AI'}</option>)}
          <option value="other">Another signal …</option>
          <option value="without">Not there, leave it out</option>
        </select>
        {picking && (groups.data ? <SignalPicker groups={groups.data} value={(chosen?.signal as SignalInfo | undefined) ?? null} onPick={pick} /> : groups.error ? <span className="error-text">{groups.error.message}</span> : <Spinner label="Reading the signals" />)}
      </div>
      {chosen && texts.map((text) => (
        <div key={text} className="answer">
          <span>“{text}” is</span>
          <select aria-label={`What ${text} is called`} value={chosen.states[text] ?? ''} onChange={(e) => choose({ ...chosen, states: { ...chosen.states, [text]: e.target.value } })}>
            <option value="" disabled>Choose a text</option>
            {[...new Set(Object.values(chosen.signal.value_table!))].map((x) => <option key={x}>{x}</option>)}
          </select>
        </div>
      ))}
      {people && <p className="muted small">{people === 1 ? 'Somebody' : `${people} people`} in the workspace of this recording confirmed <b>{ask.suggestions[at]!.name}</b> before.</p>}
      {fromAi && !people && <p className="muted small">The AI suggests <b>{fromAi.name}</b>{fromAi.why && `: ${fromAi.why}`}</p>}
      {said && !said.found.length && said.of > 0 && <p className="muted small">The AI has found nothing that fits.</p>}
      {said && missedOf(said) && <p className="muted small">{missedOf(said)}</p>}
      {!picking && at >= 0 && <Conversion wanted={wanted} x={ask.suggestions[at]!} />}
    </fieldset>
  )
}

const Conversion = ({ wanted, x }: { wanted: Wanted; x: MatchedSignal }) => (
  x.note ? <p className="muted small">{x.note}.</p> : x.factor !== 1 || x.offset !== 0 ? <p className="muted small">{x.unit} is converted to {wanted.unit}.</p> : null
)

const width = (title: string) => Math.min(Math.max(title.length * 8 + 16, 120), 260)
/** The width of a table whose columns do not all fit, so that every row has the same one. */
const sheet = (columns: Column[]) => ({ '--sheet': `${columns.reduce((sum, c) => sum + parseFloat(/[\d.]+px/.exec(c.width)![0]) + 14, 10)}px` }) as React.CSSProperties
const titleOf = ({ name, unit }: Wanted) => (unit ? `${name} (${unit})` : name)
const range = (v: Measured | null | undefined) => (!v || v.states || v.min === null || v.max === null ? '' : `${showNumber(v.min, 5)} … ${showNumber(v.max, 5)}`)

function Results() {
  const { rows, question: q, busy, selected, at } = useSearch()
  const list = useQuery({ queryKey: ['measurements'], queryFn: () => api.measurements(alsoSpace()) })
  const there = useMemo(() => list.data && new Set(list.data.map((m) => m.id)), [list.data])
  const signals = q!.signals
  const named = hasPattern(q!)
  const numbers = signals.map((_, i) => i).filter((i) => rows.some((r) => range(r.values[i])))
  const columns: Column[] = [
    { title: 'Recording', width: 'minmax(220px, 1fr)' },
    { title: 'Hits', width: '70px', right: true },
    { title: 'In total', width: '90px', right: true },
    { title: 'Longest', width: '90px', right: true },
    ...(named ? [{ title: 'Signals', width: 'minmax(200px, 1fr)', hint: 'Those for which the condition was true' }] : []),
    { title: 'Note', width: 'minmax(260px, 1.2fr)' },
    ...numbers.map((i) => ({ title: titleOf(signals[i]!), width: `${width(titleOf(signals[i]!))}px`, right: true, hint: 'Lowest and highest value in the whole recording' })),
  ]
  const { rows: sorted, sorting } = useSorted(rows, [
    (r) => r.filename, (r) => (r.state === 'done' ? r.total : null), (r) => (r.state === 'done' ? r.total_ns : null), (r) => (r.state === 'done' ? r.longest_ns : null),
    ...(named ? [(r: Row) => r.failing?.join(', ') || null] : []),
    (r) => notesOf(r) || null, ...numbers.map((i) => (r: Row) => r.values[i]?.max ?? null),
  ])
  const done = rows.filter((r) => r.state === 'done')
  const lost = rows.filter((r) => r.state === 'problem').length
  const asking = rows.filter((r) => r.state === 'asking').length
  const total = done.reduce((sum, r) => sum + r.total, 0)
  const row = rows.find((r) => r.id === selected) ?? null
  const index = sorted.findIndex((r) => r.id === selected)
  const finished = rows.length - rows.filter((r) => r.state === 'waiting' || r.state === 'reading').length
  const save = (text: string, name: string) => download(new Blob([text], { type: 'text/csv' }), name)
  return (
    <div className="search-results" style={sheet(columns)}>
      <p>Where <b>{describe(q!)}</b></p>
      <div className="results-head">
        {busy ? <><Spinner label={`${finished} of ${rows.length} recordings`} /><button type="button" onClick={stopSearch}>Stop</button></>
          : <span><b>{plural(total, 'hit')}</b> in {formatCount(done.filter((r) => r.total).length)} of {plural(rows.length, 'recording')}</span>}
        {!!lost && <span className="warning-text"><Icon name="warning" /> {plural(lost, 'recording')} could not be searched</span>}
        {!busy && !!asking && <button type="button" onClick={() => useSearch.setState({ view: 'questions' })}>{asking} wait for your answer</button>}
        <span className="spacer" />
        {at && !busy && <span className="muted small">Searched {new Date(at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}</span>}
      </div>
      <RowList label="Recordings" columns={columns} count={rows.length} selected={index < 0 ? null : index} sorting={sorting} pick={(i) => useSearch.setState({ selected: sorted[i]!.id })}
        cells={(i) => {
          const r = sorted[i]!
          const ready = r.state === 'done'
          return [r.filename, ready ? formatCount(r.total) : '–', ready && r.total ? formatLength(r.total_ns) : '', ready && r.total ? formatLength(r.longest_ns) : '',
            ...(named ? [<span key="named" title={r.failing?.join('\n')}>{r.failing?.join(', ')}</span>] : []),
            <span key="note" title={notesOf(r)} className={r.state === 'problem' ? '' : 'muted'}>{r.state === 'waiting' ? 'Waiting' : r.state === 'reading' ? 'Reading' : r.state === 'asking' ? 'Which signals are the same?' : notesOf(r)}</span>,
            ...numbers.map((k) => range(r.values[k]))]
        }} />
      <Hits q={q!} row={row} gone={!!row && !!there && !there.has(row.id)} />
      <footer>
        <button type="button" onClick={() => useSearch.setState({ view: 'setup' })}>Change the search</button>
        <span className="spacer" />
        <button type="button" disabled={busy} onClick={() => save(recordingsCsv(q!, sorted), 'recordings.csv')}><Icon name="download" /> Recordings as CSV</button>
        <button type="button" disabled={busy || !total} onClick={() => save(hitsCsv(q!, sorted), 'hits.csv')}><Icon name="download" /> Hits as CSV</button>
        <Save disabled={busy || !!asking} />
      </footer>
    </div>
  )
}

function Hits({ q, row, gone }: { q: Question; row: Row | null; gone: boolean }) {
  if (!row) return <p className="empty hits">Click a recording to see its hits.</p>
  if (!row.total) return <p className="empty hits">{row.state === 'done' ? 'The conditions are never true in this recording.' : row.problem ?? 'Not searched yet.'}</p>
  const named = hasPattern(q)
  const columns: Column[] = [
    { title: 'No.', width: '56px', right: true }, { title: 'Start (s)', width: '120px', right: true }, { title: 'End (s)', width: '120px', right: true }, { title: 'Duration', width: '100px', right: true },
    ...(named ? [{ title: 'Signals', width: 'minmax(200px, 1fr)', hint: 'Those for which the condition was true' }] : []),
    ...q.signals.map((w) => ({ title: titleOf(w), width: `minmax(${Math.max(width(titleOf(w)), 190)}px, 1fr)`, right: true, hint: 'At the start of the hit, and in brackets the lowest and highest value during it' })),
  ]
  const cell = (v: Measured | null | undefined, k: number) => {
    const value = v?.at[k]
    if (value == null) return '–'
    if (typeof value === 'string') return value
    const [low, high] = [v!.lows[k], v!.highs[k]].map((x) => (x == null ? '' : showNumber(x, 5)))
    return `${showNumber(value, 5)}${low !== high ? ` (${low} … ${high})` : ''}`
  }
  return (
    <div className="hits" style={sheet(columns)}>
      <p><b>{row.filename}</b> <span className="muted">{row.total > row.hits.length ? `The first ${formatCount(row.hits.length)} of ${formatCount(row.total)} hits. ` : ''}{gone ? 'This recording was deleted, so its hits cannot be opened.' : 'Click a hit to open the recording there.'}</span></p>
      <RowList label="Hits" columns={columns} count={row.hits.length} pick={(k) => { if (!gone) openHit(row, k) }}
        cells={(k) => {
          const { start_ns, end_ns } = row.hits[k]!
          return [formatCount(k + 1), formatSeconds(start_ns, 6), formatSeconds(end_ns, 6), formatLength(end_ns - start_ns),
            ...(named ? [<span key="named" title={row.named?.[k]?.join('\n')}>{row.named?.[k]?.join(', ')}</span>] : []), ...q.signals.map((_, i) => cell(row.values[i], k))]
        }} />
    </div>
  )
}

function Save({ disabled }: { disabled: boolean }) {
  const client = useQueryClient()
  const saved = useSearch((s) => s.name)
  const [name, setName] = useState(saved)
  useEffect(() => setName(saved), [saved])
  const searches = useQuery({ queryKey: ['searches'], queryFn: api.searches })
  const save = useMutation({
    mutationFn: () => api.saveSearch(name.trim(), toSaved(useSearch.getState())),
    onSuccess: (x) => { useSearch.setState({ name: x.name }); return client.invalidateQueries({ queryKey: ['searches'] }) },
  })
  const exists = searches.data?.some((x) => x.name === name.trim())
  return (
    <form className="save-search" onSubmit={(e) => { e.preventDefault(); if (name.trim() && !disabled) save.mutate() }}>
      {save.error && <span className="error-text" role="alert">{save.error.message}</span>}
      {save.isSuccess && saved === name && <span className="muted small" role="status">Saved</span>}
      <input aria-label="Name of the search" placeholder="Name to save it" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
      <button type="submit" disabled={disabled || !name.trim() || save.isPending}>{exists ? 'Replace' : 'Save'}</button>
    </form>
  )
}
