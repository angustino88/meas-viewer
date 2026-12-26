import { Dialog, Icon } from '../../shared/ui'

/** The same as in README.md, and as in services/roles.py and services/workspaces.py. */
const RIGHTS: [what: string, admin: boolean, owner: boolean, edit: boolean, view: boolean][] = [
  ['Open recordings and displays, see the results of the checks', true, true, true, true],
  ['Upload, change, move, delete and restore recordings', true, true, true, false],
  ['Change DBC and ARXML files, displays and checks', true, true, true, false],
  ['Share, rename, delete and restore the workspace, choose its standard display', true, true, false, false],
  ['Share a recording with everyone who can sign in', true, true, false, false],
  ['Change the owner of a workspace', true, false, false, false],
  ['See this report, and give roles', true, false, false, false],
  ['Answer the feedback of everyone, and change its state', true, false, false, false],
]

export const RolesDialog = ({ open, onClose }: { open: boolean; onClose: () => void }) => (
  <Dialog title="What the roles can do" open={open} onClose={onClose} className="roles-dialog">
    <div className="roles">
      <p>Everyone is a <b>User</b> or an <b>Administrator</b>. Users have own workspaces, and share them with others as <b>Can edit</b> or <b>Can view</b>. Administrators can do everything in every workspace.</p>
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
