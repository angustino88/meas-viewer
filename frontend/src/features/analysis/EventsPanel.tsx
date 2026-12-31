import { useQuery } from '@tanstack/react-query'
import { type FormEvent, useEffect, useId, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { CheckedSignal, Group, Operator } from '../../api/types'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { createSearch } from '../../shared/search'
import { Empty, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useHits } from '../../shared/useHits'
import { KnowledgeDialog, type KnowledgeView } from '../assistant/KnowledgeDialog'
import { patternOfEvents } from '../assistant/pattern'
import { SaveCheck } from '../checks/SaveCheck'
import { useSpaces } from '../spaces/spaces'
import { signalsOf } from '../workspace/compare'
import { drawn } from '../workspace/data'
import { type Item, listingOf, readItem } from '../workspace/rows'
import { hint, run } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { ChosenList, ColumnsButton } from './ChosenList'
import { changeCondition, changeDraft, type Condition, namesOf, newCondition, OPERATORS, searchOnly, showEvent, showRange, takesText, toQuery, useEvents } from './events'
import { listTable, useSortedBy } from './listTable'
import { useSearch } from './manySearch'
import { SignalPicker } from './SignalPicker'

const MOST_CONDITIONS = 10
const EVENTS = listTable('events', {
  number: { title: 'No.', name: 'Number', width: '56px', right: true },
  start: { title: 'Start (s)', width: '130px', right: true, always: true },
  end: { title: 'End (s)', width: '130px', right: true },
  duration: { title: 'Duration', width: '110px', right: true },
  signals: { title: 'Signals', width: 'minmax(160px, 1fr)', hint: 'Those for which the condition was true', about: 'Those for which the condition was true. Only for a search in several signals' },
})
const CHECKED = listTable('checked-signals', {
  draw: { title: '', name: 'Draw and search', width: '52px', always: true },
  signal: { title: 'Signal', width: 'minmax(120px, 1.2fr)', always: true },
  found: { title: 'Found', width: 'minmax(175px, 1.4fr)', hint: 'How often the condition was true for this signal' },
  first: { title: 'First at (s)', width: '95px', right: true },
  total: { title: 'In total', width: '72px', right: true },
  message: { title: 'Message', width: 'minmax(60px, 0.8fr)' },
})

/** Finds the times at which conditions on signals are true. */
export function EventsPanel({ measurementId, groups, workspace }: { measurementId: string; groups?: Group[]; workspace: string | null }) {
  const [saving, setSaving] = useState(false)
  const [writing, setWriting] = useState<KnowledgeView | null>(null) // a case with this search
  const space = useSpaces().data?.find((w) => w.id === workspace)?.name ?? 'this workspace'
  const { draft, query, result, current } = useEvents()
  const [problem, setProblem] = useState<string | null>(null)
  const [listed, setListed] = useState<'signals' | 'events'>('signals') // of a search with a pattern
  const many = useSearch()
  const search = useQuery({
    queryKey: ['events', measurementId, query],
    queryFn: ({ signal }) => api.events(measurementId, query!, signal),
    enabled: !!query,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 600 : false),
  })
  const data = search.data
  useEffect(() => {
    const now = useEvents.getState()
    if (data?.status !== 'ready' || data === now.result || query !== now.query) return
    if (data.duration_ns) useWorkspace.getState().setDuration(data.duration_ns)
    // After a hit was opened from a search in many recordings, P1 is already on one of them.
    const p1 = useWorkspace.getState().probes?.p1
    const at = data.events.findIndex((e) => e.start_ns === p1)
    useEvents.setState({ result: data, current: at < 0 ? null : at })
  }, [data, query]) // the same search can be started again, by a display or a check

  // Most searches are about the signal that is already selected in the graph.
  useEffect(() => {
    const { signals, active } = useWorkspace.getState()
    const { conditions } = useEvents.getState().draft
    if (active && !signals[active]!.recording && conditions.length === 1 && !conditions[0]!.signal && !conditions[0]!.pattern) changeCondition(conditions[0]!.key, { signal: signals[active]! })
  }, [])

  function submit(e: FormEvent) {
    e.preventDefault()
    const next = toQuery(draft)
    setProblem(typeof next === 'string' ? next : null)
    if (typeof next === 'string') return
    if (JSON.stringify(next) !== JSON.stringify(query)) useEvents.setState({ query: next })
    else if (search.error) search.refetch()
  }
  function writeCase() {
    const missing = toQuery(draft)
    setProblem(typeof missing === 'string' ? missing : null)
    const patterns = patternOfEvents(groups ?? [])
    if (patterns[0]) setWriting({ show: 'form', patterns, fill: { kind: 'case', title: '', pattern: patterns[0].pattern, measurement_id: measurementId } })
  }
  const { conditions, match, least } = draft
  const busy = !!query && (search.isFetching || data?.status === 'pending')
  const checked = result?.checked
  const showSignals = !!checked && listed === 'signals'
  const failing = checked?.filter((x) => x.times).length ?? 0
  const lost = checked?.filter((x) => x.problem).length ?? 0
  const longest = useMemo(() => (result?.events ?? []).reduce((most, e) => Math.max(most, e.end_ns - e.start_ns), 0), [result])
  const stale = busy || !!search.error || JSON.stringify(toQuery(draft)) !== JSON.stringify(query)

  return (
    <div className="events">
      <form className="event-form" onSubmit={submit}>
        {conditions.map((c, i) => (
          <div key={c.key} className="condition">
            {i === 0 ? <span>Find where</span> : i === 1 ? (
              <select aria-label="Combine the conditions" value={match} onChange={(e) => changeDraft({ match: e.target.value as 'all' | 'any' })}>
                <option value="all">and</option><option value="any">or</option>
              </select>
            ) : <span>{match === 'all' ? 'and' : 'or'}</span>}
            <SignalPicker groups={groups ?? []} value={c.signal} onPick={(signal) => changeCondition(c.key, { signal, pattern: null, value: c.signal?.id === signal.id ? c.value : '' })}
              pattern={c.pattern} onPattern={(pattern) => changeCondition(c.key, { signal: null, pattern, ...(c.pattern ? {} : { operator: c.operator === '>' && !c.value ? '=' : c.operator, value: '' }) })} />
            <select aria-label="Comparison" value={c.operator} onChange={(e) => changeCondition(c.key, { operator: e.target.value as Operator })}>
              {Object.entries(OPERATORS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
            {c.pattern ? <PatternValue condition={c} pattern={c.pattern} groups={groups ?? []} /> : <Value condition={c} />}
            {conditions.length > 1 && <IconButton icon="close" label="Remove this condition" onClick={() => changeDraft({ conditions: conditions.filter((x) => x !== c) })} />}
          </div>
        ))}
        <div className="condition">
          <span>for at least</span>
          <label className="inline"><input className="least" aria-label="Shortest duration in seconds" inputMode="decimal" placeholder="0" value={least} onChange={(e) => changeDraft({ least: e.target.value })} />s</label>
          <button type="button" disabled={conditions.length >= MOST_CONDITIONS} onClick={() => changeDraft({ conditions: [...conditions, newCondition()] })}><Icon name="plus" /> Add condition</button>
          <button type="submit" className="primary"><Icon name="search" /> Search</button>
        </div>
        {problem && <p className="error-text" role="alert">{problem}</p>}
        <div className="event-uses" role="group" aria-label="Use these conditions">
          <h3>Use these conditions</h3>
          <button type="button" title="Search for the same in any number of recordings" onClick={() => useSearch.setState({ open: true, view: 'setup' })}><Icon name="layers" /> Search in other recordings</button>
          {workspace && <button type="button" disabled={saving} title="Search for this in every new recording of the workspace, and show pass or fail in the list of files" onClick={() => { const missing = toQuery(draft); setProblem(typeof missing === 'string' ? missing : null); setSaving(typeof missing !== 'string') }}><Icon name="checks" /> Save as check</button>}
          {workspace && <button type="button" title="Write down what caused this. Meadas suggests it when the same is in a new recording" onClick={writeCase}><Icon name="book" /> Save as case</button>}
          {!!many.rows.length && (
            <button type="button" onClick={() => useSearch.setState({ open: true, view: many.view === 'questions' ? 'questions' : 'results' })}>
              {many.busy ? <Spinner label={`${many.rows.filter((r) => r.state !== 'waiting' && r.state !== 'reading').length} of ${many.rows.length}`} /> : `Results of ${many.rows.length} recording${many.rows.length === 1 ? '' : 's'}`}
            </button>
          )}
        </div>
      </form>
      <div className="event-results">
        {workspace && <KnowledgeDialog space={{ id: workspace, name: space }} edit open={!!writing} onClose={() => setWriting(null)} start={writing ?? undefined} recording={measurementId} groups={groups} />}
        {workspace && saving && <SaveCheck workspace={workspace} groups={groups ?? []} done={() => setSaving(false)} />}
        {search.error && <Notice tone="error">{search.error.message}</Notice>}
        <div className="results-head">
          {busy ? <Spinner label={data?.status === 'pending' ? 'Reading signals from the file' : 'Searching'} />
            : result && <span><b>{formatCount(result.total)} event{result.total === 1 ? '' : 's'}</b>{result.total > 0 && <span className="muted">, {formatLength(result.total_ns)} in total</span>}{checked && <span className="muted">, {formatCount(failing)} of {formatCount(checked.length)} signal{checked.length === 1 ? '' : 's'}</span>}</span>}
          {!busy && !!lost && <span className="warning-text"><Icon name="warning" /> {formatCount(lost)} could not be checked</span>}
          {checked && (
            <div className="segmented" role="group" aria-label="What is listed">
              <button type="button" aria-pressed={showSignals} title="Every signal that matches, and whether the condition was ever true for it" onClick={() => setListed('signals')}>Signals</button>
              <button type="button" aria-pressed={!showSignals} title="Every time range, with the signals that made it true" onClick={() => setListed('events')}>Events</button>
            </div>
          )}
          {!busy && result && stale && !search.error && <span className="muted">The conditions have changed. Search again.</span>}
          {result && !showSignals && result.total > result.events.length && <span className="muted">Only the first {formatCount(result.events.length)} are listed.</span>}
          <span className="spacer" />
          {!!result?.total && (
            <>
              <IconButton icon="up" label={hint('lastEvent')} onClick={() => run('lastEvent')} />
              <IconButton icon="down" label={hint('nextEvent')} onClick={() => run('nextEvent')} />
            </>
          )}
          {showSignals ? <ColumnsButton of={CHECKED} /> : !!result?.total && <ColumnsButton of={EVENTS} />}
        </div>
        {!result && !busy && !search.error && <Empty icon="search">Every time range in which the conditions are true appears here. Click one to put P1 and P2 on it.</Empty>}
        {showSignals && <CheckedList checked={checked} groups={groups ?? []} stale={stale} />}
        {result && result.total === 0 && !busy && !showSignals && <Empty icon="search">The conditions are never true in this recording{query?.min_duration_ns ? ' for that long' : ''}.</Empty>}
        {!!result?.total && !showSignals && (
          <ChosenList table={EVENTS} without={checked ? undefined : 'signals'} label="Events" count={result.events.length} selected={current} stale={stale} pick={showEvent}
            cells={(i) => {
              const { start_ns, end_ns } = result.events[i]!
              const names = checked && namesOf(result.events[i]!, checked)
              return { number: formatCount(i + 1), start: formatSeconds(start_ns, 6), end: formatSeconds(end_ns, 6), duration: <Length ns={end_ns - start_ns} of={longest} />, signals: names && <span title={names.join('\n')}>{names.join(', ')}</span> }
            }} />
        )}
      </div>
    </div>
  )
}

/** With a bar, so that the long ones are seen at once */
const Length = ({ ns, of }: { ns: number; of: number }) => <span className="length"><i style={{ width: `${of ? (ns / of) * 100 : 0}%` }} />{formatLength(ns)}</span>

/** The answer for each signal of a pattern. Those that made the condition true come first, and then those that could not be checked. */
function CheckedList({ checked, groups, stale }: { checked: CheckedSignal[]; groups: Group[]; stale: boolean }) {
  const ordered = useMemo(() => {
    const rank = (x: CheckedSignal) => (x.times ? 0 : x.problem ? 1 : 2)
    return [...checked].sort((a, b) => rank(a) - rank(b))
  }, [checked])
  const { rows, sorting } = useSortedBy(CHECKED, ordered, { signal: (x) => x.name, found: (x) => (x.problem ? null : x.times), first: (x) => x.first?.start_ns ?? null, total: (x) => (x.times ? x.total_ns : null), message: (x) => x.group })
  const [picked, setPicked] = useState<CheckedSignal | null>(null)
  const plotted = useWorkspace((s) => s.signals)
  const byId = signalsOf(groups)
  const longest = useMemo(() => Math.max(...checked.map((x) => x.total_ns), 0), [checked])
  const at = picked ? rows.indexOf(picked) : -1
  return (
    <ChosenList table={CHECKED} label="Signals" count={rows.length} selected={at < 0 ? null : at} stale={stale} sorting={sorting}
      pick={(i) => { setPicked(rows[i]!); if (rows[i]!.first) showRange(rows[i]!.first!) }}
      action={(i) => {
        const x = rows[i]!
        const there = byId.get(x.id)
        if (!there || x.problem) return null
        return (
          <>
            <IconButton icon={plotted[x.id] ? 'check' : 'plus'} label={plotted[x.id] ? `${x.name} is in the graph` : `Draw ${x.name}`} disabled={!!plotted[x.id]} onClick={() => useWorkspace.getState().addMany([there])} />
            {!!x.times && x.value !== null && <IconButton icon="search" label={`List every time of ${x.name} alone`} onClick={() => searchOnly(x, there.signal)} />}
          </>
        )
      }}
      cells={(i) => {
        const { name, group, source, problem, times, total_ns, first } = rows[i]!
        return {
          draw: '', signal: <span title={name}>{name}</span>,
          found: problem ? <span title={`${name} ${problem}`}>Not checked: {problem.replace(/\.$/, '')}</span> : times ? <b>{formatCount(times)} time{times === 1 ? '' : 's'}</b> : 'Never',
          first: first && formatSeconds(first.start_ns, 6), total: times ? <Length ns={total_ns} of={longest} /> : '', message: <span className="muted" title={source}>{group}</span>,
        }
      }} />
  )
}

/** A state or a number for all signals of a pattern. The states of an MF4 file are only known after its signals were read, so any text can be typed. */
function PatternValue({ condition: { key, operator, value }, pattern, groups }: { condition: Condition; pattern: string; groups: Group[] }) {
  const id = useId()
  const query = useMemo(() => ({ search: createSearch(pattern, { mode: 'wildcards', matchCase: false, comments: false }), read: readItem, first: (x: Item) => !!x.signal.value_table, most: 5000 }), [pattern])
  const { hits } = useHits(listingOf(groups).usable, query)
  const texts = useMemo(() => [...new Set(hits.flatMap(({ signal }) => Object.values(signal.value_table ?? drawn.get(signal.id)?.value_table ?? {})))], [hits])
  if (operator === 'invalid') return <span className="value" />
  const text = takesText(operator)
  return (
    <span className="value inline">
      <input aria-label="Value" autoComplete="off" list={text ? id : undefined} placeholder={text ? 'State or number' : 'Value'} title={text ? 'A state such as Failed, also with wildcards such as *fail*, or a number' : undefined}
        value={value} onChange={(e) => changeCondition(key, { value: e.target.value })} />
      <datalist id={id}>{texts.map((x) => <option key={x} value={x} />)}</datalist>
    </span>
  )
}

/** A number, or one of the texts when the signal has some. */
function Value({ condition: { key, signal, operator, value } }: { condition: Condition }) {
  if (operator === 'invalid') return <span className="value" />
  const texts = signal && (signal.value_table ?? drawn.get(signal.id)?.value_table)
  const set = (value: string) => changeCondition(key, { value })
  if (texts) {
    return (
      <select className="value" aria-label="Value" value={value} onChange={(e) => set(e.target.value)}>
        <option value="" disabled>Value</option>
        {Object.entries(texts).map(([number, text]) => <option key={number} value={number}>{text} ({number})</option>)}
      </select>
    )
  }
  return <label className="value inline"><input aria-label="Value" inputMode="decimal" placeholder="Value" value={value} onChange={(e) => set(e.target.value)} />{signal?.unit}</label>
}
