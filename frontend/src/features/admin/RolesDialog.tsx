import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { UserRole } from '../../api/types'
import { Dialog, Icon, Notice, Spinner } from '../../shared/ui'
import { RoleTable } from '../membership/Membership'
import { ROLES } from '../membership/membership'
import { useMembership } from '../membership/state'

/** The same as in README.md, and as in services/workspaces.py. What the roles can do in the whole tool is in Membership.tsx. */
const RIGHTS: [what: string, admin: boolean, owner: boolean, edit: boolean, view: boolean][] = [
  ['Open recordings, databases and displays, see the results of the checks', true, true, true, true],
  ['Upload, change, move, delete and restore recordings', true, true, true, false],
  ['Change DBC and ARXML files, displays and checks', true, true, true, false],
  ['Share, rename, delete and restore the workspace, choose its standard display', true, true, false, false],
  ['Share a recording with everyone who can sign in', true, true, false, false],
  ['Change the owner of a workspace', true, false, false, false],
  ['See this report, and give roles', true, false, false, false],
  ['Answer the feedback of everyone, and change its state', true, false, false, false],
]

export function RolesDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const limits = useMembership().data
  return (
    <Dialog title="What the roles can do" open={open} onClose={onClose} className="roles-dialog">
      <div className="roles">
        <p>Everyone begins as a <b>Visitor</b>. An administrator makes somebody a <b>Member</b> or an <b>Administrator</b>.</p>
        {limits && <RoleTable limits={limits} roles={['visitor', 'member', 'admin']} />}
        <p>In each workspace, people are <b>Owner</b>, <b>Can edit</b> or <b>Can view</b>. Both roles count: a visitor who owns a workspace still cannot share it.</p>
        <table>
          <thead><tr><th>In a workspace</th><th>Administrator</th><th>Owner</th><th>Can edit</th><th>Can view</th></tr></thead>
          <tbody>
            {RIGHTS.map(([what, ...who]) => (
              <tr key={what}><td>{what}</td>{who.map((yes, i) => <td key={i}>{yes ? <span role="img" aria-label="Yes" className="good"><Icon name="check" /></span> : <span className="muted" aria-label="No">–</span>}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
    </Dialog>
  )
}

const nameOf = (role: string) => ROLES[role as UserRole] ?? role

/** Who has given which role to whom. */
export function ChangesDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { data, error } = useQuery({ queryKey: ['role-changes'], queryFn: api.roleChanges, enabled: open, staleTime: 0 })
  return (
    <Dialog title="Changes of roles" open={open} onClose={onClose} className="roles-dialog">
      {error ? <Notice tone="error">{error.message}</Notice> : !data ? <Spinner label="Loading" /> : (
        <table className="report-table">
          <thead><tr><th>Person</th><th>From</th><th>To</th><th>By</th><th className="right">When</th></tr></thead>
          <tbody>
            {data.map((x) => (
              <tr key={`${x.at} ${x.username}`}>
                <td><b>{x.name}</b><div className="muted small">{x.username}</div></td><td>{nameOf(x.before)}</td><td>{nameOf(x.after)}</td><td>{x.by}</td>
                <td className="right">{new Date(x.at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}</td>
              </tr>
            ))}
            {!data.length && <tr><td colSpan={5} className="empty">No role was changed yet.</td></tr>}
          </tbody>
        </table>
      )}
    </Dialog>
  )
}
