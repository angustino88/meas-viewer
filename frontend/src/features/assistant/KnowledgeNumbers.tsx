import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { request } from '../../api/client'
import { formatCount } from '../../shared/format'
import { Notice, Spinner } from '../../shared/ui'
import { shareOf, tookOf } from './sharing'

type Problems = { problems: number; known: number; first: number; among_first: number; gaps: number; timed: number; hours: number | null }
type Entries = { entries: number; cases: number; proved: number; reproduced: number; unread: number; old: number; shared: number; used: number; solved: number; unsolved: number }
type Numbers = { admin: boolean; all: Problems & Entries; domains: (Problems & Entries & { name: string })[]; languages: (Problems & { name: string })[]; contradictions: number }

/** How well the assistant and the knowledge work. About problems, and never about people */
export function KnowledgeNumbers({ space }: { space: string }) {
  const [whole, setWhole] = useState(false)
  const { data, error } = useQuery({ queryKey: ['hub', space, 'insights', whole], gcTime: 0, retry: false, queryFn: () => request<Numbers>(`/hub/insights?workspace=${encodeURIComponent(space)}&whole=${whole}`) })
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!data) return <Spinner label="Counting" />
  const x = data.all
  const rows: [string, string][] = [
    ['Problems that the assistant was asked about', formatCount(x.problems)],
    ['People have said whether the cause was right', shareOf(x.known, x.problems)],
    ['The first cause was the right one', shareOf(x.first, x.known)],
    ['One of the first three causes was the right one', shareOf(x.among_first, x.known)],
    ['Time from the first question to the confirmed cause', tookOf(x.hours, x.timed)],
    ['Nothing in the knowledge has helped', shareOf(x.gaps, x.problems)],
    ['Entries in the knowledge', formatCount(x.entries)],
    ['Proved by a recording', shareOf(x.proved, x.entries)],
    ['Cases that were confirmed in several recordings', shareOf(x.reproduced, x.cases)],
    ['Marked as useful, or tried by another team', shareOf(x.used, x.entries)],
    ['Fixes that have also helped another team', shareOf(x.solved, x.solved + x.unsolved)],
    ['Written by an AI, and not read by a person yet', shareOf(x.unread, x.entries)],
    ['Not changed for two years', shareOf(x.old, x.entries)],
    ['Contradictions that nobody has settled', formatCount(data.contradictions)],
  ]
  return <>
    {data.admin && <div className="hub-row" role="group" aria-label="Numbers of">
      <button type="button" aria-pressed={!whole} onClick={() => setWhole(false)}>This workspace</button>
      <button type="button" aria-pressed={whole} onClick={() => setWhole(true)}>All teams</button>
    </div>}
    <p className="muted small">These numbers count problems, and never people. A conversation is one problem. There is no percentage for fewer than five, because it would say nothing.</p>
    <table className="file-table hub-numbers"><tbody>{rows.map(([name, value]) => <tr key={name}><th scope="row">{name}</th><td className="right">{value}</td></tr>)}</tbody></table>
    {data.domains.length > 0 && <>
      <h4>By domain</h4>
      <div className="usage-table"><table className="file-table hub-numbers">
        <thead><tr><th>Domain</th><th className="right">Problems</th><th className="right">Right cause in the first three</th><th className="right">Time</th><th className="right">Nothing has helped</th><th className="right">Entries</th><th className="right">Proved</th></tr></thead>
        <tbody>{data.domains.map((y) => <tr key={y.name}><th scope="row">{y.name}</th><td className="right">{formatCount(y.problems)}</td><td className="right">{shareOf(y.among_first, y.known)}</td><td className="right">{tookOf(y.hours, y.timed)}</td><td className="right">{shareOf(y.gaps, y.problems)}</td><td className="right">{formatCount(y.entries)}</td><td className="right">{shareOf(y.proved, y.entries)}</td></tr>)}</tbody>
      </table></div>
    </>}
    {data.languages.length > 1 && <>
      <h4>By language of the question</h4>
      <div className="usage-table"><table className="file-table hub-numbers">
        <thead><tr><th>Language</th><th className="right">Problems</th><th className="right">Right cause in the first three</th><th className="right">Nothing has helped</th></tr></thead>
        <tbody>{data.languages.map((y) => <tr key={y.name}><th scope="row">{y.name}</th><td className="right">{formatCount(y.problems)}</td><td className="right">{shareOf(y.among_first, y.known)}</td><td className="right">{shareOf(y.gaps, y.problems)}</td></tr>)}</tbody>
      </table></div>
    </>}
  </>
}
