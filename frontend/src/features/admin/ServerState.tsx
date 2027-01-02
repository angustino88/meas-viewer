import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { FailedJob, ServerPart } from '../../api/types'
import { Icon, Notice } from '../../shared/ui'
import { ago } from '../account/notifications'
import { JOBS, PARTS, sortParts, STATES, summary } from './server'

/** Whether each part of the server works. What does not is always there, and the rest on request. */
export function ServerState() {
  const [all, setAll] = useState(false)
  const { data, error } = useQuery({ queryKey: ['server-state'], queryFn: api.serverState, refetchInterval: 60_000, staleTime: 0 })
  if (error) return <Notice tone="error">The state of the server is not known. {error.message}</Notice>
  if (!data) return null
  const { tone, text } = summary(data.parts)
  const parts = sortParts(data.parts).filter((x) => all || x.state === 'bad' || x.state === 'warning')
  return (
    <section className="card server-state">
      <div className="files-head">
        <span className={`state ${tone}`}><Icon name={tone === 'good' ? 'check' : 'warning'} size={18} /></span>
        <h3>State of the server</h3>
        <span role="status">{text}</span>
        <span className="spacer" />
        <button type="button" aria-expanded={all} onClick={() => setAll(!all)}>{all ? 'Show less' : 'Show all parts'}</button>
      </div>
      {parts.length > 0 && <Parts parts={parts} />}
      {all && <Failed jobs={data.failed} />}
    </section>
  )
}

const Parts = ({ parts }: { parts: ServerPart[] }) => (
  <table className="report-table">
    <thead><tr><th>Part</th><th>State</th><th>What is known</th><th className="right">Last sign</th></tr></thead>
    <tbody>
      {parts.map((x) => (
        <tr key={x.part}>
          <td><b>{PARTS[x.part] ?? x.part}</b></td>
          <td className={`state ${x.state}`}>{STATES[x.state]}{x.since && <div className="muted small">since {time(x.since)}</div>}</td>
          <td>{x.text}</td>
          <td className="right muted" title={x.at ? time(x.at) : undefined}>{x.at ? ago(x.at) : ''}</td>
        </tr>
      ))}
    </tbody>
  </table>
)

const Failed = ({ jobs }: { jobs: FailedJob[] }) => (
  <>
    <h4>Jobs that have failed in the last 7 days</h4>
    {jobs.length === 0 ? <p className="muted">None.</p> : (
      <>
        <p className="muted small">Mostly the file is damaged, and the server works. The last 20 are here.</p>
        <table className="report-table">
          <thead><tr><th>Recording</th><th>Job</th><th>Reason</th><th className="right">When</th></tr></thead>
          <tbody>
            {jobs.map((x) => (
              <tr key={x.id}><td>{x.filename}</td><td>{JOBS[x.kind] ?? x.kind}</td><td className="reason">{x.error}</td><td className="right muted" title={time(x.at)}>{ago(x.at)}</td></tr>
            ))}
          </tbody>
        </table>
      </>
    )}
  </>
)

const time = (at: string) => new Date(at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })
