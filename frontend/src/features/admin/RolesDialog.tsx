import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import { Dialog, Icon, Notice, Spinner } from '../../shared/ui'
import { useMyTeam } from '../teams/state'
import { RoleTable } from '../teams/TeamWindow'

/** The same as in README.md, and as in services/workspaces.py. What the roles can do in the whole tool is in TeamWindow.tsx. */
const RIGHTS: [what: string, admin: boolean, owner: boolean, edit: boolean, view: boolean][] = [
  ['Open recordings, databases and displays, see the results of the checks', true, true, true, true],
  ['Upload, change, move, delete and restore recordings', true, true, true, false],
  ['Change DBC and ARXML files, displays and checks', true, true, true, false],
  ['Share, rename, delete and restore the workspace, choose its standard display', true, true, false, false],
  ['Share a recording with everyone who can sign in', true, true, false, false],
  ['Give a workspace to another team', true, false, false, false],
  ['See this report, confirm new teams, and choose their storage', true, false, false, false],
  ['Answer the feedback of everyone, and change its state', true, false, false, false],
]

export function RolesDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const limits = useMyTeam().data
  return (
    <Dialog title="What the roles can do" open={open} onClose={onClose} className="roles-dialog">
      <div className="roles">
        <p>Everyone begins as a <b>Visitor</b>, and is a <b>Member</b> in a team. An <b>Administrator</b> can do the same as a member, and a new workspace needs a team there too. Each team has <b>Managers</b>, who decide on requests to join and manage the team.</p>
        {limits && <RoleTable limits={limits} />}
        <p>In a team workspace, the managers of the team and the creator of the workspace are <b>Owner</b>. The others <b>Can edit</b> or <b>Can view</b>. Both roles apply: sharing requires a team.</p>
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

/** Who has made whom an administrator. */
export function ChangesDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { data, error } = useQuery({ queryKey: ['role-changes'], queryFn: api.roleChanges, enabled: open, staleTime: 0 })
  return (
    <Dialog title="Changes of administrators" open={open} onClose={onClose} className="roles-dialog">
      {error ? <Notice tone="error">{error.message}</Notice> : !data ? <Spinner label="Loading" /> : (
        <table className="report-table">
          <thead><tr><th>Person</th><th>What</th><th>By</th><th className="right">When</th></tr></thead>
          <tbody>
            {data.map((x) => (
              <tr key={`${x.at} ${x.username}`}>
                <td><b>{x.name}</b><div className="muted small">{x.username}</div></td><td>{x.admin ? 'Is an administrator now' : 'Is no longer an administrator'}</td><td>{x.by}</td>
                <td className="right">{new Date(x.at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}</td>
              </tr>
            ))}
            {!data.length && <tr><td colSpan={4} className="empty">No changes yet.</td></tr>}
          </tbody>
        </table>
      )}
    </Dialog>
  )
}
