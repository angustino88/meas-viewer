import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import { api } from '../../api/client'
import type { Importance, MessageDifference } from '../../api/types'
import { download } from '../../shared/download'
import { formatCount } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { csvText } from '../analysis/busTable'
import { RowList } from '../analysis/RowList'
import type { BusChoice } from '../trace/databases'
import { combine, differencesTable, LEVEL, LEVELS, linesOf, messageId, nameOf, PROBABLY, type Repeated, repeatedText, STATUS, type Status, summary, withLevels } from './compare'
import { FitDialog } from './FitDialog'
import { Details, search, SearchField, Unread } from './Messages'
import { lostQuery, placesText, UsageDialog } from './UsageDialog'

const main = (d: MessageDifference) => (d.after ?? d.before)!
const base = (name: string) => name.replace(/\.\w+$/, '')

type Row = { key: string; level: Importance } & ({ d: MessageDifference; group?: never } | { group: Repeated; d?: never })

/** What is different between two files. The first one counts as the old one. */
export function Differences({ first, second, names, space, editable }: { first: BusChoice; second: BusChoice; names: [string, string]; space: string; editable: boolean }) {
  const found = useQuery({ queryKey: ['database-comparison', first.id, first.cluster, second.id, second.cluster], queryFn: () => api.compareDatabases(first, second), staleTime: Infinity })
  const lost = useQuery(lostQuery(first, second))
  const [text, setText] = useState('')
  const [status, setStatus] = useState<Status | null>(null)
  const [levels, setLevels] = useState<ReadonlySet<Importance>>(new Set(LEVELS))
  const [combined, setCombined] = useState(true)
  const [chosen, setChosen] = useState<string | null>(null)
  const [dialog, setDialog] = useState<'usage' | 'fit' | null>(null)
  if (found.error) return <Notice tone="error">{found.error.message}</Notice>
  if (!found.data) return <Spinner label="Comparing the files" />

  const { bus } = first
  const { differences, same } = found.data
  const notes = <><Unread count={found.data.unread_before} file={names[0]} /><Unread count={found.data.unread_after} file={names[1]} /></>
  if (!differences.length) return <>{notes}<p className="empty">Both files say the same about all {formatCount(same)} messages.</p></>

  const wanted = search(text)
  const matching = withLevels(differences, levels).filter((d) => [d.before, d.after].some((m) => m && wanted.test({ name: m.name, context: messageId(bus, m) })) || d.signals.some((s) => [s.before, s.after].some((name) => name && wanted.test({ name }))))
  const listed = matching.filter((d) => !status || d.status === status)
  const { repeated, rest } = combine(listed)
  const rows: Row[] = LEVELS.flatMap((level) => [
    ...(combined ? repeated.filter((x) => x.level === level).map((group): Row => ({ key: group.key, level, group })) : []),
    ...(combined ? rest : listed).filter((d) => d.level === level).map((d): Row => ({ key: `${main(d).name}/${main(d).number}`, level, d })),
  ])
  const at = Math.max(rows.findIndex((r) => r.key === chosen), 0)
  const shown = rows[at]
  const toggle = (level: Importance) => setLevels(new Set(LEVELS.filter((x) => levels.has(x) !== (x === level))))
  const usedIn = (message: string | undefined, signal: string | null) => lost.data?.find((x) => x.message === message && x.signal === signal)?.places

  const save = () => download(new Blob([csvText(differencesTable(listed, bus))], { type: 'text/csv' }), `${base(names[0])}_and_${base(names[1])}.csv`)
  return (
    <>
      {notes}
      {!!lost.data?.length && (
        <div className="notice" role="status">
          <Icon name="warning" />
          <div>This workspace uses {lost.data.length === 1 ? 'a signal' : `${formatCount(lost.data.length)} signals`} that {lost.data.length === 1 ? 'has' : 'have'} another name in {names[1]}, or {lost.data.length === 1 ? 'is' : 'are'} gone.</div>
          <button type="button" className="link" onClick={() => setDialog('usage')}>Show where</button>
        </div>
      )}
      <div className="database-tools">
        <div className="segmented" role="group" aria-label="Which differences">
          <button type="button" aria-pressed={!status} onClick={() => setStatus(null)}>All {formatCount(matching.length)}</button>
          {(['changed', 'added', 'removed'] as const).map((s) => <button key={s} type="button" aria-pressed={status === s} onClick={() => setStatus(s)}>{STATUS[s]} {formatCount(matching.filter((d) => d.status === s).length)}</button>)}
        </div>
        <SearchField text={text} set={setText} />
        <span className="muted" role="status">{formatCount(same)} message{same === 1 ? ' is' : 's are'} the same</span>
        <span className="spacer" />
        <button type="button" title="Which of the two files describes a recording better" onClick={() => setDialog('fit')}><Icon name="checks" /> Check with a recording</button>
        <button type="button" disabled={!listed.length} title="This list with all details, for Excel or a report" onClick={save}><Icon name="download" /> Save as CSV</button>
      </div>
      <div className="database-tools" role="group" aria-label="How important">
        {LEVELS.map((level) => (
          <label key={level} className="inline" title={LEVEL[level].hint}>
            <input type="checkbox" checked={levels.has(level)} onChange={() => toggle(level)} /> <Dot level={level} /> {LEVEL[level].name} <span className="muted">{formatCount(differences.filter((d) => d.level === level).length)}</span>
          </label>
        ))}
        {repeated.length > 0 && <label className="inline" title="The same change in many messages is one row"><input type="checkbox" checked={combined} onChange={(e) => setCombined(e.target.checked)} /> Combine repeated changes</label>}
      </div>
      <div className="database-view">
        {rows.length ? (
          <RowList label="Differences" count={rows.length} selected={at} pick={(i) => setChosen(rows[i]!.key)}
            columns={[{ title: 'ID', width: '112px' }, { title: 'Message', width: '1fr' }, { title: 'Difference', width: '1fr' }]}
            cells={(i) => { const r = rows[i]!; return r.group ? groupCells(r.group) : cells(r.d, bus) }} />
        ) : <p className="empty">No difference matches.</p>}
        {shown?.group ? <Members of={shown.group} bus={bus} names={names} />
          : shown?.d && (shown.d.status === 'changed' ? <Changes d={shown.d} bus={bus} names={names} usedIn={usedIn} shortened={combined && repeated.some((x) => x.members.some((m) => main(m.message).number === main(shown.d!).number))} /> : (
            <div className="database-only">
              <p><Mark status={shown.d.status} /> This message is only in <b>{names[shown.d.after ? 1 : 0]}</b>. {shown.d.notes.join(' ')}</p>
              <Details of={shown.d.after ? second : first} number={main(shown.d).number} />
            </div>
          ))}
      </div>
      <UsageDialog open={dialog === 'usage'} onClose={() => setDialog(null)} first={first} second={second} names={names} editable={editable} />
      <FitDialog open={dialog === 'fit'} onClose={() => setDialog(null)} first={first} second={second} names={names} space={space} />
    </>
  )
}

const Dot = ({ level }: { level: Importance }) => <i className={`level ${level}`} title={LEVEL[level].name} aria-hidden="true" />
const Level = ({ level }: { level: Importance }) => <><Dot level={level} /><span className="sr-only">{LEVEL[level].name}</span></>
const Mark = ({ status }: { status: Status }) => <span className={`tag difference ${status}`}>{STATUS[status]}</span>
const Probably = () => <span className="tag difference unsure" title="The name and the ID or place are not the same, but nearly everything else is. Check it.">{PROBABLY}</span>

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

function Changes({ d, bus, names, shortened, usedIn }: { d: MessageDifference; bus: number; names: string[]; shortened: boolean; usedIn: (message: string | undefined, signal: string | null) => { kind: string; name: string }[] | undefined }) {
  const lines = linesOf(d, bus)
  const before = new Map(d.signals.map((s) => [s.after ?? s.before, s.before]))
  /** Once for each signal, at its first line. */
  const places = lines.map((x, i) => (x.signal === lines[i - 1]?.signal ? undefined : usedIn(d.before?.name, before.get(x.signal) ?? null)))
  const withNotes = lines.some((x, i) => x.note || places[i])
  return (
    <section className="database-details">
      <h3>{main(d).name} {!d.sure && <Probably />}</h3>
      <dl><div><dt>ID</dt><dd>{messageId(bus, main(d))}</dd></div>{main(d).containers.length > 0 && <div><dt>{nameOf('containers', false)}</dt><dd>{main(d).containers.join(', ')}</dd></div>}{shortened && <div className="muted">Repeated changes are in their own rows</div>}</dl>
      <div className="table-scroll">
        <table className="data-table changes">
          <thead><tr><th>Signal</th><th>What</th><th title={names[0]}>{names[0]}</th><th title={names[1]}>{names[1]}</th>{withNotes && <th>What it means</th>}</tr></thead>
          <tbody>
            {lines.map((x, i) => (
              <tr key={i}>
                <td>{x.signal === lines[i - 1]?.signal && i ? '' : x.signal ?? <span className="muted">Message</span>}</td>
                <td className="what"><Level level={x.level} />{x.status === 'changed' ? x.what : <Mark status={x.status} />}</td>
                <td>{x.before}</td><td>{x.after}</td>
                {withNotes && <td>{x.what === 'Name' && x.signal && !x.sure && <><Probably /> </>}{x.note} {places[i] && <span className="used">Used in {placesText(places[i]!)}.</span>}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

/** Everything that has the same change. */
function Members({ of, bus, names }: { of: Repeated; bus: number; names: string[] }) {
  return (
    <section className="database-details">
      <h3>{repeatedText(of)}</h3>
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
