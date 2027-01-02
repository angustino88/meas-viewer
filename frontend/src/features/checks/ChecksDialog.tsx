import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { BusRule, Checks, FindingKind, Workspace } from '../../api/types'
import { Dialog, IconButton, Notice, Spinner } from '../../shared/ui'
import { KINDS, LIMITS } from '../analysis/bus'
import { canEdit } from '../spaces/spaces'
import { describeSearch } from './checks'

const ABOUT: Record<FindingKind, string> = {
  timing: 'Missing frames, silence, and messages that start late or stop early',
  counter: 'Live counters that stand still or skip values',
  checksum: 'Incorrect checksums',
  invalid: 'Values outside of the range in the database, or marked as not available. Common in most recordings',
  error: 'Error frames on the bus',
  state: 'The CAN controller was error passive or off the bus',
  dbc: 'Messages, cycle times and lengths that are different from the DBC or ARXML file. Common when it is not up to date',
}

/** What is checked by itself in every new recording of a workspace. */
export const ChecksDialog = ({ space, open, onClose }: { space: Workspace; open: boolean; onClose: () => void }) => (
  <Dialog title={`Automatic checks in “${space.name}”`} open={open} onClose={onClose} className="checks-dialog">
    <Loaded key={space.id} space={space} />
  </Dialog>
)

function Loaded({ space }: { space: Workspace }) {
  const checks = useQuery({ queryKey: ['checks', space.id], queryFn: () => api.checks(space.id), staleTime: 0 })
  if (checks.error) return <Notice tone="error">{checks.error.message}</Notice>
  return checks.data ? <Content space={space} checks={checks.data} /> : <Spinner label="Loading" />
}

function Content({ space, checks }: { space: Workspace; checks: Checks }) {
  const client = useQueryClient()
  const editable = canEdit(space)
  const { bus, searches, cases, recordings, outdated } = checks
  const act = useMutation({
    mutationFn: (f: () => Promise<unknown>) => f(),
    onSettled: () => Promise.all(['checks', 'measurements'].map((key) => client.invalidateQueries({ queryKey: [key] }))),
  })
  const change = (rule: Partial<BusRule>) => act.mutate(() => api.setBusRule(space.id, { ...bus, ...rule }))
  const locked = !editable || act.isPending
  const something = bus.on || searches.length > 0 || cases > 0
  return (
    <div className="checks">
      <p>Every new recording of this workspace is checked after the upload, and again when its DBC or ARXML files change. The list of files shows how much was found.</p>
      <fieldset disabled={locked}>
        <label className="check head"><input type="checkbox" checked={bus.on} onChange={(e) => change({ on: e.target.checked })} /> Bus health of logs (BLF, ASC)</label>
        {bus.on && (
          <>
            <p className="muted small">Count findings of these kinds:</p>
            <ul className="kinds">
              {(Object.entries(KINDS) as [FindingKind, string][]).map(([kind, label]) => (
                <li key={kind}>
                  <label className="check" title={ABOUT[kind]}>
                    <input type="checkbox" checked={bus.kinds.includes(kind)} disabled={bus.kinds.length === 1 && bus.kinds[0] === kind}
                      onChange={(e) => change({ kinds: e.target.checked ? [...bus.kinds, kind] : bus.kinds.filter((k) => k !== kind) })} />
                    {label}
                  </label>
                  <span className="muted small">{ABOUT[kind]}</span>
                </li>
              ))}
            </ul>
            <label className="inline">Report from
              <select value={bus.limit} onChange={(e) => change({ limit: Number(e.target.value) })}>
                {LIMITS.map((n) => <option key={n} value={n}>{n} missing frame{n > 1 ? 's' : ''} in a row</option>)}
              </select>
            </label>
          </>
        )}
      </fieldset>
      <h3>Searches for events</h3>
      {searches.length === 0 && <p className="muted">{editable ? 'There are none yet. Open a recording, search in the Events panel, and choose “Save as check”.' : 'There are none.'}</p>}
      {searches.length > 0 && (
        <ul className="searches">
          {searches.map((x) => (
            <li key={x.id}>
              <div><b>{x.name}</b><div className="muted small">{describeSearch(x)}</div></div>
              {editable && <IconButton icon="trash" label={`Delete the check ${x.name}`} disabled={locked} onClick={() => { if (confirm(`Delete the check “${x.name}”?`)) act.mutate(() => api.removeCheck(x.id)) }} />}
            </li>
          ))}
        </ul>
      )}
      <h3>Known problems</h3>
      <p className="muted">{cases ? `The patterns of ${cases} solved case${cases === 1 ? '' : 's'} in the knowledge are searched too.` : 'No solved case in the knowledge has a pattern yet. If a case has one, its cause and fix are suggested for new recordings with the same pattern.'}</p>
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      {!editable && <p className="muted small">You can only view this workspace, so you cannot change its checks.</p>}
      {editable && recordings > 0 && (
        <footer>
          <span className="muted small">{!something ? 'No checks are active.' : outdated ? `${outdated} of ${recordings} recording${recordings === 1 ? '' : 's'} not checked in this way yet.` : 'All results are up to date.'}</span>
          <button type="button" className={outdated && something ? 'primary' : ''} disabled={locked} onClick={() => act.mutate(() => api.runChecks(space.id))}>Check all recordings again</button>
        </footer>
      )}
    </div>
  )
}
