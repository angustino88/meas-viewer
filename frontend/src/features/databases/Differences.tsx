import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useMemo, useState } from 'react'
import type { Importance, LostSignal, MessageDifference } from '../../api/types'
import { download } from '../../shared/download'
import { formatCount } from '../../shared/format'
import { Popup } from '../../shared/Popup'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { csvText } from '../analysis/busTable'
import { RowList } from '../analysis/RowList'
import type { BusChoice } from '../trace/databases'
import { BitLayouts } from './BitLayout'
import { countLevels, differencesTable, EFFECT, keyOf, LEVEL, LEVELS, linesOf, listRows, type ListRow, messageId, nameOf, partnerNames, type Repeated, repeatedText, STATUS, type Status, summary, withLevels } from './compare'
import { FitDialog } from './FitDialog'
import { Dot, Level, Mark, Probably } from './marks'
import { Details, search, SearchField, Unread } from './Messages'
import { currentNode, messagesOf, type NodeFilter, nodeText, ofNode } from './nodes'
import { comparisonQuery, messageQuery } from './queries'
import type { Recording } from './RecordingChoice'
import { Report } from './Report'
import { useReviewed } from './reviewed'
import { SideBySide } from './SideBySide'
import { Tabs } from './Tabs'
import { lostQuery, placesText, UsageDialog } from './UsageDialog'
import { Values } from './Values'

const main = (d: MessageDifference) => (d.after ?? d.before)!
const base = (name: string) => name.replace(/\.\w+$/, '')
/** Who looks at another node looks at other changes, so everything has to be reviewed again. */
const comparisonKey = (first: BusChoice, second: BusChoice, node: NodeFilter | null) => [...[first, second].map((x) => `${x.id}/${x.cluster}`), ...(node ? [node.role, node.name] : [])].join(' ')

interface Props { first: BusChoice; second: BusChoice; names: [string, string]; space: string; editable: boolean; node: NodeFilter | null }
const NONE: MessageDifference[] = []
const ROLE_TEXT = { any: 'sends or receives', sends: 'sends', receives: 'receives' }
const NOTHING = { any: 'It has no messages in these files.', sends: 'It sends nothing in these files.', receives: 'It receives nothing in these files.' }
type Tab = 'changes' | 'bits' | 'all' | 'values'

/** What is different between two files. The first one counts as the old one. */
export function Differences({ first, second, names, space, editable, node: asked }: Props) {
  const found = useQuery(comparisonQuery(first, second))
  const node = currentNode(found.data?.nodes ?? [], asked)
  const lost = useQuery(lostQuery(first, second))
  const [text, setText] = useState('')
  const [status, setStatus] = useState<Status | null>(null)
  const [levels, setLevels] = useState<ReadonlySet<Importance>>(new Set()) // none: all of them
  const [combined, setCombined] = useState(true)
  const [open, setOpen] = useState(false) // only what nobody has reviewed yet
  const [chosen, setChosen] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('changes')
  const [recording, setRecording] = useState<Recording>({ id: '', channel: null })
  const [dialog, setDialog] = useState<'usage' | 'fit' | 'export' | null>(null)
  const [printing, setPrinting] = useState(false)
  const { reviewed, setReviewed } = useReviewed(comparisonKey(first, second, node))
  const { bus } = first
  const everything = found.data?.differences ?? NONE
  // There can be thousands of messages, so this is not done again for each click.
  const differences = useMemo(() => ofNode(everything, node), [everything, node?.name, node?.role])
  const counts = useMemo(() => countLevels(differences), [differences])
  const full = useMemo(() => new Map(everything.map((d) => [keyOf(d), d])), [everything])
  const wanted = useMemo(() => search(text), [text])
  const inLevels = useMemo(() => {
    const matching = differences.filter((d) => [d.before, d.after].some((m) => m && wanted.test({ name: m.name, context: messageId(bus, m) })) || d.signals.some((s) => [s.before, s.after].some((name) => name && wanted.test({ name }))))
    return levels.size ? withLevels(matching, levels) : matching
  }, [differences, wanted, levels, bus])
  const listed = useMemo(() => inLevels.filter((d) => !status || d.status === status), [inLevels, status])
  const all = useMemo(() => listRows(listed, combined), [listed, combined])
  if (found.error) return <Notice tone="error">{found.error.message}</Notice>
  if (!found.data) return <Spinner label="Comparing the files" />

  const same = node ? messagesOf(found.data.nodes, node) - differences.length : found.data.same
  const notes = <><Unread count={found.data.unread_before} file={names[0]} /><Unread count={found.data.unread_after} file={names[1]} /></>
  if (!differences.length) return <>{notes}<div className="all-same"><Icon name="check" size={28} /><strong>No differences{node && ` for ${nodeText(found.data.nodes, node.name)}`}</strong><span>{node && !same ? NOTHING[node.role] : `Both files say the same about all ${formatCount(same)} message${same === 1 ? '' : 's'}${node ? ` that it ${ROLE_TEXT[node.role]}` : ''}.`}</span></div></>

  const rows = open ? all.filter((r) => !reviewed.has(r.key)) : all
  const at = Math.max(rows.findIndex((r) => r.key === chosen), 0)
  const shown = rows[at]
  const done = all.filter((r) => reviewed.has(r.key)).length
  const repeats = combined ? all.flatMap((r) => r.group ?? []) : []

  const toggle = (level: Importance) => setLevels(new Set(LEVELS.filter((x) => levels.has(x) !== (x === level))))
  const go = (to: number) => { const row = rows[to]; if (row) setChosen(row.key) }
  /** When only the rest is listed, the next one takes the place of a reviewed one. */
  const review = (row: ListRow, on: boolean) => { if (open && on) setChosen((rows[at + 1] ?? rows[at - 1])?.key ?? null); setReviewed(row.key, on) }
  const usedIn = (message: string | undefined, signal: string | null) => lost.data?.find((x) => x.message === message && x.signal === signal)?.places
  const save = () => { setDialog(null); download(new Blob([csvText(differencesTable(listed, bus))], { type: 'text/csv' }), `${base(names[0])}_and_${base(names[1])}${node ? `_${node.name}` : ''}.csv`) }

  const controls = shown && (
    <>
      <label className="inline" title="This browser remembers what you have looked at"><input type="checkbox" checked={reviewed.has(shown.key)} onChange={(e) => review(shown, e.target.checked)} /> Reviewed</label>
      <IconButton icon="up" label="The one above" disabled={at === 0} onClick={() => go(at - 1)} />
      <IconButton icon="down" label="The one below" disabled={at >= rows.length - 1} onClick={() => go(at + 1)} />
    </>
  )
  return (
    <>
      {notes}
      <div className="database-summary">
        <div role="group" aria-label="How important">
          {LEVELS.map((level) => (
            <button key={level} type="button" aria-pressed={levels.has(level)} disabled={!counts[level]} title={`${LEVEL[level].hint}.\nClick to list only these`} onClick={() => toggle(level)}>
              <b>{formatCount(counts[level])}</b><span><Dot level={level} />{LEVEL[level].name}</span><small>{EFFECT[level]}</small>
            </button>
          ))}
        </div>
        <div className="fact"><b>{formatCount(same)}</b><span>The same</span><small>In both files</small></div>
        <Usage lost={lost.data} show={() => setDialog('usage')} />
      </div>
      <div className="database-tools">
        <SearchField text={text} set={setText} />
        <div className="segmented" role="group" aria-label="Which differences">
          <button type="button" aria-pressed={!status} onClick={() => setStatus(null)}>All {formatCount(inLevels.length)}</button>
          {(['changed', 'added', 'removed'] as const).map((s) => <button key={s} type="button" aria-pressed={status === s} onClick={() => setStatus(s)}>{STATUS[s]} {formatCount(inLevels.filter((d) => d.status === s).length)}</button>)}
        </div>
        <label className="inline" title="The same change in many messages is one row"><input type="checkbox" checked={combined} onChange={(e) => setCombined(e.target.checked)} /> Combine repeated changes</label>
        <label className="inline"><input type="checkbox" checked={open} onChange={(e) => setOpen(e.target.checked)} /> Hide reviewed</label>
        <span className="spacer" />
        <button type="button" title="Which of the two files describes a recording better" onClick={() => setDialog('fit')}><Icon name="checks" /> Check with a recording</button>
        <Popup open={dialog === 'export'} onClose={() => setDialog(null)} width={270}
          button={<button type="button" disabled={!listed.length} aria-expanded={dialog === 'export'} onClick={() => setDialog(dialog === 'export' ? null : 'export')}><Icon name="download" /> Export</button>}>
          <div className="export-menu">
            <button type="button" onClick={save}><span>Save as CSV<small>With all details, for Excel</small></span></button>
            <button type="button" onClick={() => { setDialog(null); setPrinting(true) }}><span>Print a report<small>On paper, or as a PDF for others</small></span></button>
          </div>
        </Popup>
      </div>
      <div className="database-view">
        <div className="database-list">
          {rows.length ? (
            <RowList label="Differences" count={rows.length} selected={at} pick={go}
              columns={[{ title: 'ID', width: '112px' }, { title: 'Message', width: '1fr' }, { title: 'Difference', width: '1fr' }, { title: '', width: '16px' }]}
              cells={(i) => { const r = rows[i]!; return [...(r.group ? groupCells(r.group) : cells(r.d, bus)).map((x, k) => (reviewed.has(r.key) ? <span key={k} className="reviewed">{x}</span> : x)), reviewed.has(r.key) && <span title="Reviewed" className="reviewed"><Icon name="check" size={14} /><span className="sr-only">Reviewed</span></span>] }} />
          ) : <p className="empty">{all.length ? 'Everything is reviewed.' : 'No difference matches.'}</p>}
          <footer>
            <div className="progress" role="img" aria-label={`${done} of ${all.length} reviewed`}><i style={{ width: `${all.length ? (100 * done) / all.length : 0}%` }} /></div>
            <span className="muted" role="status">{formatCount(done)} of {formatCount(all.length)} reviewed</span>
          </footer>
        </div>
        {shown?.group ? <Members of={shown.group} bus={bus} names={names} controls={controls} />
          : shown?.d && (shown.d.status === 'changed' ? (
            <Changes key={shown.key} d={shown.d} full={full.get(shown.key)!} first={first} second={second} names={names} usedIn={usedIn} space={space} controls={controls} tab={tab} setTab={setTab} recording={recording} setRecording={setRecording}
              repeated={repeats.some((x) => x.members.some((m) => keyOf(m.message) === shown.key))} />
          ) : (
            <Details key={shown.key} of={shown.d.after ? second : first} number={main(shown.d).number} head={controls}
              note={<p><Mark status={shown.d.status} /> Only in <b>{names[shown.d.after ? 1 : 0]}</b>. {shown.d.notes.join(' ')}</p>} />
          ))}
      </div>
      <UsageDialog open={dialog === 'usage'} onClose={() => setDialog(null)} first={first} second={second} names={names} editable={editable} />
      <FitDialog open={dialog === 'fit'} onClose={() => setDialog(null)} first={first} second={second} names={names} space={space} recording={recording} setRecording={setRecording} />
      {printing && <Report rows={all} bus={bus} names={names} files={[first.label, second.label]} same={same} counts={counts} done={() => setPrinting(false)}
        limits={[...(node ? [`what ${nodeText(found.data.nodes, node.name)} ${ROLE_TEXT[node.role]}`] : []), ...LEVELS.filter((x) => levels.has(x)).map((x) => LEVEL[x].name), ...(status ? [STATUS[status]] : []), ...(wanted.empty ? [] : [`“${text.trim()}”`])]} />}
    </>
  )
}

/** Does the workspace need the names of the old file? */
function Usage({ lost, show }: { lost: LostSignal[] | undefined; show: () => void }) {
  if (!lost?.length) return <div className="fact"><b>{lost ? 0 : '…'}</b><span>Used in this workspace</span><small>{lost ? 'No display or check loses a signal' : 'Looking at displays and checks'}</small></div>
  return (
    <button type="button" className="affected" onClick={show} title="Show which displays and checks these are">
      <b>{formatCount(lost.length)}</b><span><Icon name="warning" size={14} /> Used in this workspace</span><small>Renamed or gone signals. <u>Show where</u></small>
    </button>
  )
}

function cells(d: MessageDifference, bus: number): ReactNode[] {
  const m = main(d)
  return [
    <><Level level={d.level} />{messageId(bus, m)}</>,
    <span title={m.name}>{m.name}</span>,
    d.status === 'changed' ? <span title={summary(d)}>{!d.sure && <><Probably /> </>}{summary(d)}</span> : <Mark status={d.status} />,
  ]
}

const groupCells = (x: Repeated): ReactNode[] => [
  <><Level level={x.level} /><span className="muted">Repeated</span></>,
  `${formatCount(x.messages)} messages`,
  <span title={repeatedText(x)}>{repeatedText(x)}</span>,
]

interface ChangesProps extends Omit<Props, 'editable' | 'node'> {
  d: MessageDifference // what the list has of it
  full: MessageDifference
  repeated: boolean
  controls: ReactNode
  tab: Tab
  setTab: (to: Tab) => void
  recording: Recording
  setRecording: (to: Recording) => void
  usedIn: (message: string | undefined, signal: string | null) => { kind: string; name: string }[] | undefined
}

function Changes({ d: listed, full, repeated, first, second, names, space, controls, tab, setTab, recording, setRecording, usedIn }: ChangesProps) {
  const [every, setEvery] = useState(false)
  const d = every ? full : listed
  const lines = linesOf(d, first.bus)
  const left = linesOf(full, first.bus).length - lines.length
  const m = main(full)
  const tabs: { id: Tab; name: string }[] = [{ id: 'changes', name: 'Changes' }, { id: 'bits', name: 'Bit layout' }, { id: 'all', name: 'All signals' }, ...(m.containers.length ? [] : [{ id: 'values' as const, name: 'Values' }])]
  const at = tabs.some((t) => t.id === tab) ? tab : 'changes'
  return (
    <section className="database-details">
      <div className="detail-head"><h3>{m.name}</h3><span className="muted">{messageId(first.bus, m)}</span>{!full.sure && <Probably />}<span className="spacer" />{controls}</div>
      {m.containers.length > 0 && <dl><div><dt>{nameOf('containers', false)}</dt><dd>{m.containers.join(', ')}</dd></div></dl>}
      <Tabs label="Details" tabs={tabs} chosen={at} choose={setTab} />
      {at === 'changes' ? (
        <>
          <Lines lines={lines} d={full} names={names} usedIn={usedIn} />
          {(left > 0 || every) && <p className="muted">{every ? 'All changes of this message are listed. ' : `${formatCount(left)} more change${left === 1 ? '' : 's'}${repeated ? ' of this message, which many others have too' : ' of this message'}. `}<button type="button" className="link" onClick={() => setEvery(!every)}>{every ? 'Show less' : 'Show all'}</button></p>}
        </>
      ) : at === 'values' ? <Values first={first} second={second} numbers={{ before: full.before!.number, after: full.after!.number }} names={names} space={space} recording={recording} setRecording={setRecording} />
        : <Both d={full} first={first} second={second} names={names} view={at} />}
    </section>
  )
}

function Lines({ lines, d, names, usedIn }: { lines: ReturnType<typeof linesOf>; d: MessageDifference; names: string[]; usedIn: ChangesProps['usedIn'] }) {
  const before = new Map(d.signals.map((s) => [s.after ?? s.before, s.before]))
  /** Once for each signal, at its first line. */
  const places = lines.map((x, i) => (x.signal === lines[i - 1]?.signal ? undefined : usedIn(d.before?.name, before.get(x.signal) ?? null)))
  const withNotes = lines.some((x, i) => x.note || places[i])
  return (
    <div className="table-scroll">
      <table className="data-table changes">
        <thead><tr><th>Signal</th><th>What</th><th title={names[0]}>{names[0]}</th><th title={names[1]}>{names[1]}</th>{withNotes && <th>What it means</th>}</tr></thead>
        <tbody>
          {lines.map((x, i) => (
            <tr key={i} className={x.signal === lines[i + 1]?.signal ? 'more' : ''}>
              <td>{x.signal === lines[i - 1]?.signal && i ? '' : x.signal ?? <span className="muted">Message</span>}</td>
              <td className="what"><Level level={x.level} />{x.status === 'changed' ? x.what : <Mark status={x.status} />}</td>
              <td className="old">{x.before}</td><td className="new">{x.after}</td>
              {withNotes && <td>{x.what === 'Name' && x.signal && !x.sure && <><Probably /> </>}{x.note} {places[i] && <span className="used">Used in {placesText(places[i]!)}.</span>}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** What needs everything that both files say about the message. */
function Both({ d, first, second, names, view }: { d: MessageDifference; first: BusChoice; second: BusChoice; names: [string, string]; view: 'bits' | 'all' }) {
  const before = useQuery(messageQuery(first, d.before!.number)), after = useQuery(messageQuery(second, d.after!.number))
  const error = before.error ?? after.error
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!before.data || !after.data) return <Spinner label="Loading" />
  if (view === 'all') return <SideBySide d={d} before={before.data} after={after.data} names={names} />
  const old = partnerNames(d)
  const levelsOf = (side: 'before' | 'after') => new Map(d.signals.flatMap((s) => (s[side] === null ? [] : [[s[side], s.level] as const])))
  return <BitLayouts sides={[
    { title: names[0], message: before.data, levels: levelsOf('before') },
    { title: names[1], message: after.data, levels: levelsOf('after'), partner: (name) => old.get(name) ?? name },
  ]} />
}

/** Everything that has the same change. */
function Members({ of, bus, names, controls }: { of: Repeated; bus: number; names: string[]; controls: ReactNode }) {
  return (
    <section className="database-details">
      <div className="detail-head"><h3>{repeatedText(of)}</h3><span className="spacer" />{controls}</div>
      <p className="muted">The same change in {formatCount(of.messages)} messages{of.ofSignals && of.members.length > of.messages ? `, at ${formatCount(of.members.length)} signals` : ''}, from {names[0]} to {names[1]}. {of.note}</p>
      <div className="table-scroll">
        <table className="data-table changes">
          <thead><tr><th>ID</th><th>Message</th>{of.ofSignals && <th>Signal</th>}</tr></thead>
          <tbody>{of.members.map(({ message, signal }, i) => <tr key={i}><td>{messageId(bus, main(message))}</td><td>{main(message).name}</td>{of.ofSignals && <td>{signal}</td>}</tr>)}</tbody>
        </table>
      </div>
    </section>
  )
}
