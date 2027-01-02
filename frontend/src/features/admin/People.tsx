import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { PersonRow, Report } from '../../api/types'
import { formatBytes, formatCount } from '../../shared/format'
import { Icon, Notice } from '../../shared/ui'
import { useMe } from '../login/Login'
import { teamAddress } from '../teams/state'
import { space } from '../teams/teams'
import { Pager, usePages } from './Pager'
import { AWAY_DAYS, findPeople, type PeopleBy, type PeopleKind, type PeopleState, peopleTable, sortPeople } from './report'
import { ChangesDialog, RolesDialog } from './RolesDialog'
import { date, save } from './save'

const TABS: [PeopleKind, string][] = [['all', 'All'], ['team', 'In a team'], ['none', 'Without a team'], ['admin', 'Administrators']]
const STATES: [PeopleState, string][] = [['all', 'Everyone'], ['full', 'Near or above the limit'], ['away', `Not signed in for ${AWAY_DAYS} days`], ['disabled', 'Disabled']]

/** All people, their teams, and who is an administrator. Made for thousands of them. */
export function People({ report }: { report: Report }) {
  const client = useQueryClient()
  const me = useMe().data?.user
  const [search, setSearch] = useState('')
  const [kind, setKind] = useState<PeopleKind>('all')
  const [state, setState] = useState<PeopleState>('all')
  const [sorting, setSorting] = useState<{ by: PeopleBy; down: boolean }>({ by: 'name', down: false })
  const [dialog, setDialog] = useState<'roles' | 'changes' | null>(null)
  const give = useMutation({
    mutationFn: ({ person, admin }: { person: PersonRow; admin: boolean }) => api.makeAdmin(person.id, admin),
    onSuccess: async (_, { person }) => {
      if (person.id === me?.id) { await client.invalidateQueries({ queryKey: ['me'] }); location.hash = '#/' }
    },
    onSettled: () => Promise.all(['report', 'role-changes'].map((key) => client.invalidateQueries({ queryKey: [key] }))),
  })
  function set(person: PersonRow, admin: boolean) {
    const question = admin
      ? `Make ${person.name} an administrator? Administrators can open, change and delete everything in all workspaces and teams, and make others administrators.`
      : person.id === me?.id ? 'Give up your own role as an administrator? Only another administrator can give it back.'
        : `${person.name} will lose access to the workspaces and teams of others. The person's own team membership is not affected.`
    if (confirm(question)) give.mutate({ person, admin })
  }

  // The tabs say how many each of them has, with the other filters as they are.
  const count = (kind: PeopleKind) => findPeople(report.people, { search, kind, state }).length
  const rows = sortPeople(findPeople(report.people, { search, kind, state }), sorting.by, sorting.down)
  const pages = usePages(rows, `${kind} ${state} ${search} ${sorting.by} ${sorting.down}`)
  const head = (by: PeopleBy, label: string, right = false) => {
    const on = sorting.by === by
    return (
      <th className={right ? 'right' : ''} aria-sort={on ? (sorting.down ? 'descending' : 'ascending') : undefined}>
        <button type="button" className="sort" onClick={() => setSorting({ by, down: on ? !sorting.down : by !== 'name' && by !== 'team' })}>{label}{on && <Icon name={sorting.down ? 'down' : 'up'} size={12} />}</button>
      </th>
    )
  }
  const filtered = rows.length !== report.people.length
  return (
    <section className="people-list">
      <div className="files-head">
        <h3>People</h3>
        <button type="button" onClick={() => setDialog('roles')}>What the roles can do</button>
        <button type="button" onClick={() => setDialog('changes')}>Changes of administrators</button>
        <span className="spacer" />
        <button type="button" disabled={!rows.length} title={filtered ? 'Only matching people' : 'All people'} onClick={() => save('people', peopleTable(report, rows))}><Icon name="download" /> Save as CSV</button>
      </div>
      <div className="files-head people-tools">
        <label className="search"><Icon name="search" /><input type="search" aria-label="Search people" placeholder="Search by name or team" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
        <div className="segmented" role="group" aria-label="Team or role">
          {TABS.map(([x, label]) => <button key={x} type="button" aria-pressed={kind === x} onClick={() => setKind(x)}>{label} <span className="muted">{formatCount(count(x))}</span></button>)}
        </div>
        <label className="inline">Show
          <select value={state} onChange={(e) => setState(e.target.value as PeopleState)}>{STATES.map(([x, label]) => <option key={x} value={x}>{label}</option>)}</select>
        </label>
      </div>
      {give.error && <Notice tone="error">{give.error.message}</Notice>}
      <table className="report-table">
        <thead><tr>{head('name', 'Name')}{head('team', 'Team')}<th>Administrator</th>{head('used_bytes', 'My workspace')}{head('last_login_at', 'Last sign-in', true)}</tr></thead>
        <tbody>
          {pages.shown.map((p) => {
            const part = p.used_bytes / p.quota_bytes
            const own = p.id === me?.id
            return (
              <tr key={p.id}>
                <td className="full-name"><b>{p.name}</b>{own && ' (you)'}{!p.active && ' (disabled)'}<div className="muted small">{p.username}</div></td>
                <td>{p.team_id ? <><a href={teamAddress(p.team_id)}>{p.team}</a>{p.manager && <div className="muted small">Manager</div>}</> : <span className="muted">No team</span>}</td>
                <td>
                  <label className="check"><input type="checkbox" aria-label={`${p.name} is an administrator`} checked={p.role === 'admin'} disabled={p.fixed || give.isPending} onChange={(e) => set(p, e.target.checked)} />{p.fixed && <span className="muted small">By the settings of the server</span>}</label>
                </td>
                <td><span className={`meter ${part >= 1 ? 'critical' : part >= 0.8 ? 'warning' : ''}`}><i style={{ width: `${Math.min(100, part * 100)}%` }} /></span> {formatBytes(p.used_bytes)} <span className="muted">of {space(p.quota_bytes)}</span></td>
                <td className="right">{date(p.last_login_at)}</td>
              </tr>
            )
          })}
          {!rows.length && <tr><td colSpan={5} className="empty">No matching people. <button type="button" onClick={() => { setSearch(''); setKind('all'); setState('all') }}>Show everyone</button></td></tr>}
        </tbody>
      </table>
      <Pager {...pages} what="people" />
      <p className="muted hint">People are in this list after they have signed in for the first time.</p>
      <RolesDialog open={dialog === 'roles'} onClose={() => setDialog(null)} />
      <ChangesDialog open={dialog === 'changes'} onClose={() => setDialog(null)} />
    </section>
  )
}
