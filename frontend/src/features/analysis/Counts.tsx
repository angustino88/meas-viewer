import type { ReactNode } from 'react'
import { formatCount } from '../../shared/format'

export interface Count<K extends string> { key: K; label: string; count: number; about?: string; tone?: 'critical' | 'warning' | 'good' }

/** How many rows there are of each kind. A click shows only these, and a second one all again. */
export function Counts<K extends string>({ label, all, of, value, set, about }: { label: string; all: number; of: Count<K>[]; value: K | null; set: (value: K | null) => void; about?: string }) {
  return (
    <div className="segmented counts" role="group" aria-label={label}>
      <button type="button" aria-pressed={!value} title={about} onClick={() => set(null)}>All <b>{formatCount(all)}</b></button>
      {of.map(({ key, label, count, about, tone }) => (
        <button key={key} type="button" className={count && tone ? tone : ''} aria-pressed={value === key} disabled={!count && value !== key} title={about} onClick={() => set(value === key ? null : key)}>{label} <b>{formatCount(count)}</b></button>
      ))}
    </div>
  )
}

/** The line between the tools of a panel and its list */
export const CountsLine = ({ children }: { children: ReactNode }) => <div className="counts-line">{children}</div>
