import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { BusComparison } from '../../api/types'
import { busName } from '../../shared/buses'
import { formatCount } from '../../shared/format'
import { Notice, Spinner } from '../../shared/ui'
import { LEVEL, LEVELS, STATUS } from './compare'

/** All buses of two files with how much is different. A click opens one of them. */
export function Buses({ first, second, names, pick }: { first: string; second: string; names: [string, string]; pick: (before: string, after: string) => void }) {
  const found = useQuery({ queryKey: ['database-buses', first, second], queryFn: () => api.compareBuses(first, second), staleTime: Infinity })
  if (found.error) return <Notice tone="error">{found.error.message}</Notice>
  if (!found.data) return <Spinner label="Comparing all buses" />
  const number = (n: number, key: string) => <td key={key} className="right">{n ? formatCount(n) : <span className="muted">–</span>}</td>
  const name = (x: BusComparison, side: 'before' | 'after') => {
    if (x[side] === null) return <span className="muted">Not in this file</span>
    return x[side] || <span className="muted">The whole file</span>
  }
  return (
    <div className="database-buses table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <th>Bus</th><th>{names[0]}</th><th>{names[1]}</th><th className="right">The same</th>
            {(['changed', 'added', 'removed'] as const).map((s) => <th key={s} className="right">{STATUS[s]}</th>)}
            {LEVELS.map((level) => <th key={level} className="right" title={LEVEL[level].hint}><i className={`level ${level}`} aria-hidden="true" />{LEVEL[level].name}</th>)}
            <th />
          </tr>
        </thead>
        <tbody>
          {found.data.map((x, i) => (
            <tr key={i}>
              <td>{busName(x.bus)}</td><td>{name(x, 'before')}</td><td>{name(x, 'after')}</td>
              {x.before !== null && x.after !== null
                ? <>{number(x.same, 'same')}{(['changed', 'added', 'removed', ...LEVELS] as const).map((key) => number(x[key], key))}<td><button type="button" aria-label={`Show ${x.before || x.after}`} onClick={() => pick(x.before!, x.after!)}>Show</button></td></>
                : <td colSpan={8} className="muted">{formatCount(x.messages)} message{x.messages === 1 ? '' : 's'} only here</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
