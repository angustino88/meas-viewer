import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { PersonRow, Report, UserRole } from '../../api/types'
import { formatBytes, formatCount } from '../../shared/format'
import { Icon, Notice } from '../../shared/ui'
import { useMe } from '../login/Login'
import { LIMIT, ROLES } from '../membership/membership'
import { useMembership } from '../membership/state'
import { Pager, usePages } from './Pager'
import { AWAY_DAYS, findPeople, type PeopleBy, type PeopleState, peopleTable, sortPeople } from './report'
import { ChangesDialog, RolesDialog } from './RolesDialog'
import { date, save } from './save'

const TABS: [UserRole | 'all', string][] = [['all', 'All'], ['visitor', 'Visitors'], ['member', 'Members'], ['admin', 'Administrators']]
const STATES: [PeopleState, string][] = [['all', 'Everybody'], ['full', 'Near or above the limit'], ['away', `Not signed in for ${AWAY_DAYS} days`], ['disabled', 'Disabled']]

/** All people, and their roles. Made for thousands of them. */
export function People({ report, showOwn }: { report: Report; showOwn: (person: PersonRow) => void }) {
  const client = useQueryClient()
  const me = useMe().data?.user
  const [search, setSearch] = useState('')
  const [role, setRole] = useState<UserRole | 'all'>('all')
  const [state, setState] = useState<PeopleState>('all')
  const [sorting, setSorting] = useState<{ by: PeopleBy; down: boolean }>({ by: 'name', down: false })
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set())
  const [dialog, setDialog] = useState<'roles' | 'changes' | null>(null)
  const limits = useMembership().data
  const onSettled = () => Promise.all(['report', 'membership-requests', 'role-changes'].map((key) => client.invalidateQueries({ queryKey: [key] })))
  const give = useMutation({
    mutationFn: ({ person, role }: { person: PersonRow; role: UserRole }) => api.giveRole(person.id, role),
    onSuccess: async (_, { person }) => {
      if (person.id === me?.id) { await client.invalidateQueries({ queryKey: ['me'] }); location.hash = '#/' }
    },
    onSettled,
  })
  const giveAll = useMutation({ mutationFn: ({ ids, role }: { ids: string[]; role: 'visitor' | 'member' }) => api.giveRoles(ids, role), onSuccess: () => setTicked(new Set()), onSettled })
  const busy = give.isPending || giveAll.isPending
  const after = (role: UserRole) => {
    const limit = limits && formatBytes(limits[LIMIT[role]])
    return `${role === 'visitor' ? ', with one workspace, and without sharing, pins and the AI' : ''}${limit ? `. The limit is ${limit}` : ''}. Nothing is deleted, also not what is above the limit.`
  }
  function set(person: PersonRow, role: UserRole) {
    const less = `${role === 'visitor' ? 'a visitor' : 'a member'}${after(role)}`
    const question = role === 'admin'
      ? `Make ${person.name} an administrator? Administrators can open, change and delete everything in all workspaces, and give roles to others.`
      : person.id === me?.id ? 'Give up your own role as an administrator? Only another administrator can give it back.'
        : person.role === 'admin' ? `${person.name} will lose access to the workspaces of others, and be ${less}`
          : role === 'visitor' ? `${person.name} will be ${less}` : null
    if (!question || confirm(question)) give.mutate({ person, role })
  }

  // The tabs say how many each of them has, with the other filters as they are.
  const matching = findPeople(report.people, { search, role: 'all', state })
  const rows = sortPeople(role === 'all' ? matching : matching.filter((p) => p.role === role), sorting.by, sorting.down)
  const filters = `${role} ${state} ${search}`
  const pages = usePages(rows, `${filters} ${sorting.by} ${sorting.down}`)
  // Only those who are in the list: nobody gets a role without being seen.
  const free = rows.filter((p) => !p.fixed && p.id !== me?.id)
  const chosen = free.filter((p) => ticked.has(p.id))
  const freeHere = pages.shown.filter((p) => !p.fixed && p.id !== me?.id)
  const here = freeHere.filter((p) => ticked.has(p.id)).length
  const tick = (people: PersonRow[], on: boolean) => {
    const next = new Set(chosen.map((p) => p.id))
    for (const p of people) if (on) next.add(p.id); else next.delete(p.id)
    setTicked(next)
  }
  const setAll = (role: 'visitor' | 'member') => {
    const people = chosen.filter((p) => p.role !== role)
    const admins = people.filter((p) => p.role === 'admin').length
    const who = people.length === 1 ? people[0]!.name : `${formatCount(people.length)} people`
    const lost = admins ? ` ${admins === 1 ? 'One administrator loses' : `${formatCount(admins)} administrators lose`} access to the workspaces of others.` : ''
    if (confirm(`${who} will be ${people.length === 1 ? 'a ' : ''}${role}${people.length === 1 ? '' : 's'}${after(role)}${lost}`)) giveAll.mutate({ ids: people.map((p) => p.id), role })
  }
  const head = (by: PeopleBy, label: string, right = false) => {
    const on = sorting.by === by
    return (
      <th className={right ? 'right' : ''} aria-sort={on ? (sorting.down ? 'descending' : 'ascending') : undefined}>
        <button type="button" className="sort" onClick={() => setSorting({ by, down: on ? !sorting.down : by !== 'name' })}>{label}{on && <Icon name={sorting.down ? 'down' : 'up'} size={12} />}</button>
      </th>
    )
  }
  const filtered = rows.length !== report.people.length
  const error = give.error ?? giveAll.error
  return (
    <section className="people-list">
      <div className="files-head">
        <h3>People and roles</h3>
        <button type="button" onClick={() => setDialog('roles')}>What the roles can do</button>
        <button type="button" onClick={() => setDialog('changes')}>Changes of roles</button>
        <span className="spacer" />
        <button type="button" disabled={!rows.length} title={filtered ? 'Only the people who match' : 'All people'} onClick={() => save('people', peopleTable(report, rows))}><Icon name="download" /> Save as CSV</button>
      </div>
      <div className="files-head people-tools">
        <label className="search"><Icon name="search" /><input type="search" aria-label="Search people" placeholder="Search a name" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
        <div className="segmented" role="group" aria-label="Role">
          {TABS.map(([x, label]) => <button key={x} type="button" aria-pressed={role === x} onClick={() => setRole(x)}>{label} <span className="muted">{formatCount(x === 'all' ? matching.length : matching.filter((p) => p.role === x).length)}</span></button>)}
        </div>
        <label className="inline">Show
          <select value={state} onChange={(e) => setState(e.target.value as PeopleState)}>{STATES.map(([x, label]) => <option key={x} value={x}>{label}</option>)}</select>
        </label>
      </div>
      {error && <Notice tone="error">{error.message}</Notice>}
      {chosen.length > 0 && (
        <div className="people-chosen" role="region" aria-label="Selected people">
          <b>{formatCount(chosen.length)} selected</b>
          {chosen.length < free.length && <button type="button" onClick={() => tick(free, true)}>Select all {formatCount(free.length)}</button>}
          <span className="spacer" />
          <button type="button" disabled={busy || chosen.every((p) => p.role === 'member')} onClick={() => setAll('member')}>Make members</button>
          <button type="button" disabled={busy || chosen.every((p) => p.role === 'visitor')} onClick={() => setAll('visitor')}>Make visitors</button>
          <button type="button" onClick={() => setTicked(new Set())}>Clear selection</button>
        </div>
      )}
      <table className="report-table">
        <thead>
          <tr>
            <th className="select"><input type="checkbox" aria-label="Select everybody on this page" disabled={!freeHere.length} checked={here > 0 && here === freeHere.length} ref={(x) => { if (x) x.indeterminate = here > 0 && here < freeHere.length }} onChange={(e) => tick(freeHere, e.target.checked)} /></th>
            {head('name', 'Name')}{head('role', 'Role')}{head('workspaces', 'Own workspaces', true)}{head('used_bytes', 'Stored')}{head('last_login_at', 'Last sign-in', true)}
          </tr>
        </thead>
        <tbody>
          {pages.shown.map((p) => {
            const part = p.used_bytes / p.quota_bytes
            const own = p.id === me?.id
            return (
              <tr key={p.id} className={ticked.has(p.id) ? 'chosen' : ''}>
                <td className="select"><input type="checkbox" aria-label={`Select ${p.name}`} title={own ? 'Change your own role in the list' : undefined} disabled={p.fixed || own} checked={!p.fixed && !own && ticked.has(p.id)} onChange={(e) => tick([p], e.target.checked)} /></td>
                <td className="full-name"><b>{p.name}</b>{own && ' (you)'}{!p.active && ' (disabled)'}<div className="muted small">{p.username}</div></td>
                <td>
                  <select aria-label={`Role of ${p.name}`} value={p.role} disabled={p.fixed || busy} onChange={(e) => set(p, e.target.value as UserRole)}>
                    {(['visitor', 'member', 'admin'] as const).map((x) => <option key={x} value={x}>{ROLES[x]}</option>)}
                  </select>
                  {p.fixed && <div className="muted small">By the settings of the server</div>}
                </td>
                <td className="right"><button type="button" className="link" title={`Show the workspaces of ${p.name}`} aria-label={`Show the workspaces of ${p.name}: ${p.workspaces}`} onClick={() => showOwn(p)}>{p.workspaces}</button></td>
                <td><span className={`meter ${part >= 1 ? 'critical' : part >= 0.8 ? 'warning' : ''}`}><i style={{ width: `${Math.min(100, part * 100)}%` }} /></span> {formatBytes(p.used_bytes)} <span className="muted">of {formatBytes(p.quota_bytes)}</span></td>
                <td className="right">{date(p.last_login_at)}</td>
              </tr>
            )
          })}
          {!rows.length && <tr><td colSpan={6} className="empty">Nobody matches. <button type="button" onClick={() => { setSearch(''); setRole('all'); setState('all') }}>Show everybody</button></td></tr>}
        </tbody>
      </table>
      <Pager {...pages} what="people" />
      <p className="muted hint">People are in this list after they have signed in for the first time. Then they are visitors.</p>
      <RolesDialog open={dialog === 'roles'} onClose={() => setDialog(null)} />
      <ChangesDialog open={dialog === 'changes'} onClose={() => setDialog(null)} />
    </section>
  )
}
