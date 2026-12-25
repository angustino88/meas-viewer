import type { DatabaseMessage, DatabaseSignal, MessageDifference } from '../../api/types'
import { Level, Mark, Probably } from './marks'
import { partnerNames } from './compare'
import { cellText, COLUMNS, RIGHT, titleOf } from './Messages'

/** Every signal of a message in one table. Where the files differ, a cell has the old and the new value. */
export function SideBySide({ d, before, after, names }: { d: MessageDifference; before: DatabaseMessage; after: DatabaseMessage; names: [string, string] }) {
  const old = partnerNames(d)
  const about = new Map(d.signals.map((s) => [s.after ?? s.before!, s]))
  const find = (m: DatabaseMessage, name: string) => m.signals.find((s) => s.name === name)
  const rows = [
    ...after.signals.map((now) => ({ now, then: about.get(now.name)?.status === 'added' ? undefined : find(before, old.get(now.name) ?? now.name) })),
    ...d.signals.filter((s) => s.status === 'removed').map((s) => ({ now: undefined, then: find(before, s.before!) })),
  ].filter((r): r is { now: DatabaseSignal; then: DatabaseSignal | undefined } | { now: undefined; then: DatabaseSignal } => !!(r.now ?? r.then))
  const columns = COLUMNS.filter((what) => rows.some(({ now, then }) => (now && cellText(now, what)) || (then && cellText(then, what))))
  const cell = (then: string | undefined, now: string | undefined) => {
    if (then === undefined || now === undefined) return now ?? then
    return then === now ? <span className="muted">{now}</span> : <><del>{then || '–'}</del> <ins>{now || '–'}</ins></>
  }
  return (
    <div className="table-scroll">
      <table className="data-table side-by-side" aria-label={`All signals, with the values of ${names[0]} and ${names[1]} where they differ`}>
        <thead><tr><th>Signal</th>{columns.map((what) => <th key={what} className={RIGHT.has(what) ? 'right' : ''}>{titleOf(what)}</th>)}</tr></thead>
        <tbody>
          {rows.map(({ now, then }) => {
            const change = about.get((now ?? then)!.name)
            return (
              <tr key={(now ?? then)!.name} className={change?.status === 'removed' && !now ? 'gone' : ''}>
                <td>
                  <span className="side-name">{change ? <Level level={change.level} /> : <i className="level same" aria-hidden="true" />}{then && now && then.name === now.name ? now.name : cell(then?.name, now?.name)}
                    {change && change.status !== 'changed' && <Mark status={change.status} />}{change && !change.sure && <Probably />}</span>
                </td>
                {columns.map((what) => {
                  const [a, b] = [then && cellText(then, what), now && cellText(now, what)]
                  const text = a !== undefined && b !== undefined && a !== b ? `${a || '–'} → ${b || '–'}` : b ?? a ?? ''
                  return <td key={what} className={RIGHT.has(what) ? 'right number' : 'long'} title={text.length > 30 ? text : undefined}>{cell(a, b)}</td>
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
