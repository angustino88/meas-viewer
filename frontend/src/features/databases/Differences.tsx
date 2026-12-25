import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { DatabaseMessageHead, MessageDifference } from '../../api/types'
import { download } from '../../shared/download'
import { formatCount } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { csvText } from '../analysis/busTable'
import { RowList } from '../analysis/RowList'
import type { BusChoice } from '../trace/databases'
import { differencesTable, linesOf, messageId, nameOf, STATUS, type Status, summary, withoutMinor } from './compare'
import { Details, search, SearchField, Unread } from './Messages'

const main = (d: MessageDifference) => (d.after ?? d.before)!
const base = (name: string) => name.replace(/\.\w+$/, '')

/** What is different between two files. The first one counts as the old one. */
export function Differences({ first, second, names }: { first: BusChoice; second: BusChoice; names: string[] }) {
  const found = useQuery({ queryKey: ['database-comparison', first.id, first.cluster, second.id, second.cluster], queryFn: () => api.compareDatabases(first, second), staleTime: Infinity })
  const [text, setText] = useState('')
  const [status, setStatus] = useState<Status | null>(null)
  const [minor, setMinor] = useState(true)
  const [chosen, setChosen] = useState<DatabaseMessageHead | null>(null)
  if (found.error) return <Notice tone="error">{found.error.message}</Notice>
  if (!found.data) return <Spinner label="Comparing the files" />

  const { bus } = first
  const all = minor ? found.data.differences : withoutMinor(found.data.differences)
  const same = found.data.same + found.data.differences.length - all.length
  const wanted = search(text)
  const matching = all.filter((d) => [d.before, d.after].some((m) => m && wanted.test({ name: m.name, context: messageId(bus, m) })) || d.signals.some((s) => [s.before, s.after].some((name) => name && wanted.test({ name }))))
  const listed = matching.filter((d) => !status || d.status === status)
  const at = Math.max(listed.findIndex((d) => main(d).name === chosen?.name && main(d).number === chosen.number), 0)
  const shown = listed[at]
  const notes = <><Unread count={found.data.unread_before} file={names[0]} /><Unread count={found.data.unread_after} file={names[1]} /></>
  if (!found.data.differences.length) return <>{notes}<p className="empty">Both files say the same about all {formatCount(same)} messages.</p></>

  const save = () => download(new Blob([csvText(differencesTable(listed, bus))], { type: 'text/csv' }), `${base(names[0]!)}_and_${base(names[1]!)}.csv`)
  return (
    <>
      {notes}
      <div className="database-tools">
        <div className="segmented" role="group" aria-label="Which differences">
          <button type="button" aria-pressed={!status} onClick={() => setStatus(null)}>All {formatCount(matching.length)}</button>
          {(['changed', 'added', 'removed'] as const).map((s) => <button key={s} type="button" aria-pressed={status === s} onClick={() => setStatus(s)}>{STATUS[s]} {formatCount(matching.filter((d) => d.status === s).length)}</button>)}
        </div>
        <SearchField text={text} set={setText} />
        <label className="inline" title="Without them, only what changes how frames are read, their length and cycle time, and names are left"><input type="checkbox" checked={minor} onChange={(e) => setMinor(e.target.checked)} /> Comments, nodes and limits too</label>
        <span className="muted" role="status">{formatCount(same)} message{same === 1 ? ' is' : 's are'} the same</span>
        <span className="spacer" />
        <button type="button" disabled={!listed.length} title="This list with all details, for Excel or a report" onClick={save}><Icon name="download" /> Save as CSV</button>
      </div>
      <div className="database-view">
        {listed.length ? (
          <RowList label="Differences" count={listed.length} selected={at} pick={(i) => setChosen(main(listed[i]!))}
            columns={[{ title: 'ID', width: '96px' }, { title: 'Message', width: '1fr' }, { title: 'Difference', width: '1fr' }]}
            cells={(i) => { const d = listed[i]!, m = main(d); return [messageId(bus, m), <span title={m.name}>{m.name}</span>, d.status === 'changed' ? <span title={summary(d)}>{summary(d)}</span> : <Mark status={d.status} />] }} />
        ) : <p className="empty">No difference matches.</p>}
        {shown && (shown.status === 'changed' ? <Changes d={shown} bus={bus} names={names} /> : (
          <div className="database-only">
            <p><Mark status={shown.status} /> This message is only in <b>{names[shown.after ? 1 : 0]}</b>.</p>
            <Details of={shown.after ? second : first} number={main(shown).number} />
          </div>
        ))}
      </div>
    </>
  )
}

const Mark = ({ status }: { status: Status }) => <span className={`tag difference ${status}`}>{STATUS[status]}</span>

function Changes({ d, bus, names }: { d: MessageDifference; bus: number; names: string[] }) {
  const lines = linesOf(d, bus)
  return (
    <section className="database-details">
      <h3>{main(d).name}</h3>
      <dl><div><dt>ID</dt><dd>{messageId(bus, main(d))}</dd></div>{main(d).containers.length > 0 && <div><dt>{nameOf('containers', false)}</dt><dd>{main(d).containers.join(', ')}</dd></div>}</dl>
      <div className="table-scroll">
        <table className="data-table changes">
          <thead><tr><th>Signal</th><th>What</th><th title={names[0]}>{names[0]}</th><th title={names[1]}>{names[1]}</th></tr></thead>
          <tbody>
            {lines.map((x, i) => (
              <tr key={i}>
                <td>{x.signal === lines[i - 1]?.signal && i ? '' : x.signal ?? <span className="muted">Message</span>}</td>
                <td>{x.status === 'changed' ? x.what : <Mark status={x.status} />}</td>
                <td>{x.before}</td><td>{x.after}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
