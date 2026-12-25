import { useEffect } from 'react'
import { formatCount } from '../../shared/format'
import { printPage } from '../../shared/print'
import type { Importance } from '../../api/types'
import { alikeText, LEVEL, LEVELS, linesOf, type ListRow, messageId, repeatedText, type ReviewText, STATUS } from './compare'

interface Props { rows: ListRow[]; bus: number; names: [string, string]; files: [string, string]; same: number; counts: Record<Importance, number>; limits: string[]; reviewOf: ReviewText; done: () => void }

/** The comparison on paper, or as a PDF from the print dialog. It is only on the page while it is printed. */
export function Report({ rows, bus, names, files, same, counts, limits, reviewOf, done }: Props) {
  useEffect(() => {
    const title = document.title
    document.title = `${names[0]} and ${names[1]}`
    void printPage().finally(() => { document.title = title; done() })
  }, [])
  return (
    <article className="database-report">
      <h1>Comparison of two databases</h1>
      <table className="facts-table"><tbody>
        <tr><th>Old file</th><td>{files[0]}</td></tr>
        <tr><th>New file</th><td>{files[1]}</td></tr>
        <tr><th>Date</th><td>{new Date().toLocaleDateString('en-GB', { dateStyle: 'long' })}</td></tr>
        <tr><th>Messages</th><td>{LEVELS.map((x) => `${LEVEL[x].name}: ${formatCount(counts[x])}`).join(', ')}. The same: {formatCount(same)}</td></tr>
        {limits.length > 0 && <tr><th>Shown</th><td>Only a part: {limits.join(', ')}</td></tr>}
      </tbody></table>
      {LEVELS.map((level) => { const some = rows.filter((r) => r.level === level); return some.length > 0 && (
        <section key={level}>
          <h2>{LEVEL[level].name}</h2>
          <p>{LEVEL[level].hint}.</p>
          {some.map((r) => <Entry key={r.key} r={r} bus={bus} names={names} review={reviewOf(r)} />)}
        </section>
      ) })}
    </article>
  )
}

function Entry({ r, bus, names, review: { by, comments } }: { r: ListRow; bus: number; names: [string, string]; review: ReturnType<ReviewText> }) {
  const said = <>{by && <p>Reviewed by {by}</p>}{comments?.split('\n').map((x, i) => <p key={i}>{x}</p>)}</>
  if (r.group) {
    const messages = [...new Set(r.group.members.map(({ message: m }) => (m.after ?? m.before)!.name))]
    return <div className="report-entry"><h3>{repeatedText(r.group)}</h3><p>In {formatCount(r.group.messages)} messages: {messages.join(', ')}</p>{said}</div>
  }
  const m = (r.d.after ?? r.d.before)!
  const title = <h3>{messageId(bus, m)} {m.name}{r.d.status !== 'changed' && `: ${STATUS[r.d.status]}`}{(!r.d.sure || r.d.by_hand) && ` (${r.d.by_hand ? 'chosen by hand' : 'probably renamed'}${r.d.alike === null ? '' : `, ${alikeText(r.d.alike)} alike`})`}</h3>
  if (r.d.status !== 'changed') return <div className="report-entry">{title}<p>Only in {names[r.d.after ? 1 : 0]}. {r.d.notes.join(' ')}</p>{said}</div>
  return (
    <div className="report-entry">
      {title}
      <table>
        <thead><tr><th>Signal</th><th>What</th><th>{names[0]}</th><th>{names[1]}</th><th>What it means</th></tr></thead>
        <tbody>{linesOf(r.d, bus).map((x, i) => <tr key={i}><td>{x.signal ?? 'Message'}</td><td>{x.what}</td><td>{x.before}</td><td>{x.after}</td><td>{[LEVEL[x.level].name, x.note].filter(Boolean).join('. ')}</td></tr>)}</tbody>
      </table>
      {said}
    </div>
  )
}
