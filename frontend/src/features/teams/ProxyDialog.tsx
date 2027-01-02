import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Team, TeamPerson } from '../../api/types'
import { Dialog, Icon, Notice } from '../../shared/ui'
import { useRefreshTeams } from './state'
import { today } from './teams'

const CAN = ['Approve or decline requests to join the team', 'Approve or decline requests for an additional AI budget', 'Approve or decline services of the development team']
const CANNOT = ['Change the name, the cost center, the AI token or the limits', 'View the bills, or object to them', 'Add or remove members, or change roles', 'Access restricted workspaces']

/** Who answers for a manager who is away. */
export function ProxyDialog({ team, manager, own, onClose }: { team: Team; manager: TeamPerson | undefined; own: boolean; onClose: () => void }) {
  return (
    <Dialog title={own || !manager ? 'Your proxy' : `Proxy for ${manager.name}`} open={!!manager} onClose={onClose} className="team-dialog">
      {manager && <Form key={manager.user_id} team={team} manager={manager} own={own} done={onClose} />}
    </Dialog>
  )
}

function Form({ team, manager, own, done }: { team: Team; manager: TeamPerson; own: boolean; done: () => void }) {
  const refresh = useRefreshTeams()
  const { proxy } = manager
  const members = team.people.filter((x) => x.role === 'member')
  const [user, setUser] = useState(proxy?.user_id ?? members[0]?.user_id ?? '')
  const [first, setFirst] = useState(proxy?.first_day ?? today())
  const [last, setLast] = useState(proxy?.last_day ?? '')
  const onSuccess = async () => { await refresh(); done() }
  const save = useMutation({ mutationFn: () => api.setProxy(team.id, manager.user_id, { user_id: user, first_day: first, last_day: last || null }), onSuccess })
  const end = useMutation({ mutationFn: () => api.endProxy(team.id, manager.user_id), onSuccess })
  const error = save.error ?? end.error, busy = save.isPending || end.isPending
  const submit = (e: FormEvent) => { e.preventDefault(); if (user && first && !busy) save.mutate() }
  const name = members.find((x) => x.user_id === user)?.name
  if (!members.length) return <p className="muted">All members of the team are managers and can already decide on requests. Only a member without this role can be a proxy.</p>
  return (
    <div className="team-window">
      <p>A proxy decides on requests to the team {own ? 'while you are absent. You can still decide on requests yourself.' : `while ${manager.name} is absent.`}</p>
      <form onSubmit={submit}>
        <label>Proxy<select value={user} onChange={(e) => setUser(e.target.value)}>{members.map((x) => <option key={x.user_id} value={x.user_id}>{x.name}</option>)}</select></label>
        <div className="pair even">
          <label>From<input type="date" required value={first} onChange={(e) => setFirst(e.target.value)} /></label>
          <label>To (optional)<input type="date" min={first > today() ? first : today()} value={last} onChange={(e) => setLast(e.target.value)} /></label>
        </div>
        <div className="plans">
          {([['Permitted', 'check', CAN], ['Not permitted', 'close', CANNOT]] as const).map(([title, icon, what]) => (
            <section key={title} className="plan" aria-label={title}><header><h3>{title}</h3></header><ul>{what.map((x) => <li key={x} className={icon === 'close' ? 'without' : ''}><Icon name={icon} size={15} /><span>{x}</span></li>)}</ul></section>
          ))}
        </div>
        {error && <Notice tone="error">{error.message}</Notice>}
        <footer>
          <span className="muted small">{name} and the other managers will be notified.</span>
          {proxy && <button type="button" disabled={busy} onClick={() => end.mutate()}>Remove proxy</button>}
          <button type="submit" className="primary" disabled={!user || !first || busy}>Save</button>
        </footer>
      </form>
    </div>
  )
}
