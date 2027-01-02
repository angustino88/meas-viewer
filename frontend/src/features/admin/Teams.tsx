import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Report, TeamRow } from '../../api/types'
import { formatBytes, formatCount } from '../../shared/format'
import { Dialog, Icon, Notice } from '../../shared/ui'
import { teamAddress, useRefreshTeams } from '../teams/state'
import { list, space } from '../teams/teams'
import { Pager, usePages } from './Pager'
import { findTeamRows, teamsTable } from './report'
import { save } from './save'

/** All teams with their cost center and storage. */
export function Teams({ report }: { report: Report }) {
  const [search, setSearch] = useState('')
  const [changed, setChanged] = useState<TeamRow | null>(null)
  const rows = findTeamRows(report.teams, search)
  const pages = usePages(rows, search)
  return (
    <section>
      <div className="files-head">
        <h3>Teams</h3>
        <label className="search"><Icon name="search" /><input type="search" aria-label="Search teams" placeholder="Search by name or cost center" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
        <span className="spacer" />
        <button type="button" disabled={!rows.length} onClick={() => save('teams', teamsTable(rows))}><Icon name="download" /> Save as CSV</button>
      </div>
      <table className="report-table">
        <thead><tr><th>Team</th><th>Cost center</th><th>Managers</th><th className="right">People</th><th className="right">Workspaces</th><th>Stored</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>
          {pages.shown.map((x) => {
            const part = x.quota_bytes ? x.used_bytes / x.quota_bytes : 1
            return (
            <tr key={x.id}>
              <td className="full-name"><b>{x.name}</b>{x.about && <div className="muted small">{x.about}</div>}</td>
              <td>{x.cost_center}</td>
              <td>{list(x.managers)}</td>
              <td className="right">{formatCount(x.people)}</td>
              <td className="right">{formatCount(x.workspaces)}</td>
              <td><span className={`meter ${part >= 1 ? 'critical' : part >= 0.8 ? 'warning' : ''}`}><i style={{ width: `${Math.min(100, part * 100)}%` }} /></span> {formatBytes(x.used_bytes)} <span className="muted">of {space(x.quota_bytes)}</span></td>
              <td className="actions"><a className="button" href={teamAddress(x.id)} aria-label={`Open the team ${x.name}`}>Open</a> <button type="button" aria-label={`Change the storage of ${x.name}`} onClick={() => setChanged(x)}>Storage</button></td>
            </tr>
            )
          })}
          {!rows.length && <tr><td colSpan={7} className="empty">{search ? `No results for “${search}”.` : 'No teams yet.'}</td></tr>}
        </tbody>
      </table>
      <Pager {...pages} what="teams" />
      <Dialog title={changed ? `Storage of ${changed.name}` : 'Storage'} open={!!changed} onClose={() => setChanged(null)} className="quota-dialog">
        {changed && <Storage key={changed.id} team={changed} done={() => setChanged(null)} />}
      </Dialog>
    </section>
  )
}

function Storage({ team, done }: { team: TeamRow; done: () => void }) {
  const refresh = useRefreshTeams()
  const [gb, setGb] = useState(String(team.quota_bytes / 1e9))
  const bytes = Math.round(Number(gb) * 1e9)
  const change = useMutation({ mutationFn: () => api.setTeamQuota(team.id, bytes), onSuccess: async () => { await refresh(); done() } })
  const ready = gb.trim() !== '' && bytes >= 0 && bytes !== team.quota_bytes
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && !change.isPending) change.mutate() }
  return (
    <form className="team-window" onSubmit={submit}>
      <p>The limit applies to all workspaces of the team together. Current usage: {formatBytes(team.used_bytes)}.</p>
      <label>Limit in GB<input type="number" min={0} step="any" required value={gb} onChange={(e) => setGb(e.target.value)} /></label>
      {bytes < team.used_bytes && <p className="muted small">The limit is below the current usage. Nothing is deleted, but new uploads are blocked.</p>}
      {change.error && <Notice tone="error">{change.error.message}</Notice>}
      <footer><button type="submit" className="primary" disabled={!ready || change.isPending}>Save</button></footer>
    </form>
  )
}
