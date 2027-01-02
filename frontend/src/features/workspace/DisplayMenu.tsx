import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Group, SavedDisplay } from '../../api/types'
import { Popup } from '../../shared/Popup'
import { Icon, IconButton } from '../../shared/ui'
import { spaceOf, useSpaces } from '../spaces/spaces'
import { capture } from './display'
import { openDisplay } from './openDisplay'
import { capturePanels, panelSignals } from './panels'
import { hint, run, useLayout } from './shortcuts'
import { useWorkspace } from './store'

/** Displays belong to the workspace, not to a recording: the same arrangement for every test drive. */
export function DisplayMenu({ measurementId, groups, mine }: { measurementId: string; groups: Group[]; mine: boolean }) {
  const open = useLayout((s) => s.displays)
  return (
    <Popup open={open} onClose={() => useLayout.setState({ displays: false })} width={330} button={
      <button type="button" aria-expanded={open} title={hint('displays')} onClick={() => run('displays')}><Icon name="layout" /> Displays</button>
    }>
      <Content measurementId={measurementId} groups={groups} mine={mine} />
    </Popup>
  )
}

function Content({ measurementId, groups, mine }: { measurementId: string; groups: Group[]; mine: boolean }) {
  const client = useQueryClient()
  const [name, setName] = useState('')
  const workspace = spaceOf(measurementId)
  const editable = mine || !workspace // without the workspace of the recording, they are those of the user
  const displays = useQuery({ queryKey: ['displays', workspace], queryFn: () => api.displays(workspace) })
  const owner = useSpaces().data?.find((w) => w.id === workspace)?.role === 'owner'
  const refresh = () => client.invalidateQueries({ queryKey: ['displays'] })
  const star = useMutation({ mutationFn: (d: SavedDisplay) => api.setStandard(d.id, !d.standard), onSettled: refresh })
  const open = useMutation({ mutationFn: (d: SavedDisplay) => openDisplay(d, measurementId, groups, mine) })
  const save = useMutation({
    mutationFn: () => api.saveDisplay(workspace, name.trim(), { ...capture(useWorkspace.getState(), groups, undefined, panelSignals()), panels: capturePanels(groups) }),
    onSuccess: () => { setName(''); return refresh() },
  })
  const remove = useMutation({ mutationFn: (d: SavedDisplay) => api.removeDisplay(d.id), onSettled: refresh })
  const exists = displays.data?.some((d) => d.name === name.trim())
  const error = displays.error ?? open.error ?? save.error ?? remove.error ?? star.error

  function submit(e: FormEvent) {
    e.preventDefault()
    if (name.trim()) save.mutate()
  }
  return (
    <div className="display-menu">
      {displays.data?.length === 0 && <p className="muted">{!editable ? 'There are no displays in this workspace. You can only view it, so you cannot save one.' : <>Save the graph and the choices in the panels below it: the filter of the trace, the search in Events, Bus health and the XY plot. Open them with any other recording of this workspace.</>}</p>}
      {!!displays.data?.length && (
        <ul>
          {displays.data.map((d) => (
            <li key={d.id}>
              <button type="button" className="display-name" disabled={open.isPending} onClick={() => open.mutate(d)}><span className="name">{d.name}</span>{d.standard && !owner && <span className="tag" title="Opens automatically with every recording that is new to you">Standard</span>}<span className="muted small">{new Date(d.updated_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })}</span></button>
              {owner && <IconButton icon="star" className={d.standard ? 'on starred' : ''} aria-pressed={d.standard} disabled={star.isPending} onClick={() => star.mutate(d)}
                label={d.standard ? 'Standard display. Click so that new recordings open empty again' : 'Make this the standard display: it opens automatically with new recordings, for everyone in this workspace'} />}
              {editable && <IconButton icon="trash" label={`Delete the display ${d.name}`} disabled={remove.isPending} onClick={() => { if (confirm(`Delete the display “${d.name}”?`)) remove.mutate(d) }} />}
            </li>
          ))}
        </ul>
      )}
      {editable && <form onSubmit={submit}>
        <input aria-label="Name of the display" placeholder="Name for the current display" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        <button type="submit" className="primary" disabled={!name.trim() || save.isPending}>{exists ? 'Replace' : 'Save'}</button>
      </form>}
      {error && <p className="error-text" role="alert">{error.message}</p>}
    </div>
  )
}
