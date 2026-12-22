import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Group, SavedDisplay } from '../../api/types'
import { Popup } from '../../shared/Popup'
import { Icon, IconButton } from '../../shared/ui'
import { apply, capture, createComputed, parseDisplay } from './display'
import { forgetResults, reloadGroups } from './groups'
import { hint, run, useLayout } from './shortcuts'
import { useWorkspace } from './store'

/** Opens a saved display, with its computed signals if the user may create them. */
export async function openDisplay(saved: SavedDisplay, measurementId: string, groups: Group[], mine: boolean) {
  const display = parseDisplay(saved.content)
  if (!display) throw new Error('This display was saved by a newer version and cannot be opened.')
  const now = mine ? await createComputed(display, measurementId, groups, () => reloadGroups(measurementId)) : groups
  if (now !== groups) forgetResults(measurementId)
  const missing = apply(display, now)
  useLayout.setState({
    displays: false,
    notice: missing.length ? `Not in this recording: ${missing.slice(0, 8).join(', ')}${missing.length > 8 ? ` and ${missing.length - 8} more` : ''}.` : null,
  })
}

/** Displays belong to the user, not to a recording: the same arrangement for every test drive. */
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
  const empty = useWorkspace((s) => !s.panes.length)
  const [name, setName] = useState('')
  const displays = useQuery({ queryKey: ['displays'], queryFn: api.displays })
  const refresh = () => client.invalidateQueries({ queryKey: ['displays'] })
  const open = useMutation({ mutationFn: (d: SavedDisplay) => openDisplay(d, measurementId, groups, mine) })
  const save = useMutation({
    mutationFn: () => api.saveDisplay(name.trim(), capture(useWorkspace.getState(), groups)),
    onSuccess: () => { setName(''); return refresh() },
  })
  const remove = useMutation({ mutationFn: (d: SavedDisplay) => api.removeDisplay(d.id), onSettled: refresh })
  const exists = displays.data?.some((d) => d.name === name.trim())
  const error = displays.error ?? open.error ?? save.error ?? remove.error

  function submit(e: FormEvent) {
    e.preventDefault()
    if (name.trim() && !empty) save.mutate()
  }
  return (
    <div className="display-menu">
      {displays.data?.length === 0 && <p className="muted">Save the signals, lanes, colors and scaling of the graph, and open them with any other recording.</p>}
      {!!displays.data?.length && (
        <ul>
          {displays.data.map((d) => (
            <li key={d.id}>
              <button type="button" className="display-name" disabled={open.isPending} onClick={() => open.mutate(d)}><span className="name">{d.name}</span><span className="muted small">{new Date(d.updated_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })}</span></button>
              <IconButton icon="trash" label={`Delete the display ${d.name}`} disabled={remove.isPending} onClick={() => { if (confirm(`Delete the display “${d.name}”?`)) remove.mutate(d) }} />
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={submit}>
        <input aria-label="Name of the display" placeholder={empty ? 'Draw a signal to save a display' : 'Name for the current display'} maxLength={120} value={name} disabled={empty} onChange={(e) => setName(e.target.value)} />
        <button type="submit" className="primary" disabled={!name.trim() || empty || save.isPending}>{exists ? 'Replace' : 'Save'}</button>
      </form>
      {error && <p className="error-text" role="alert">{error.message}</p>}
    </div>
  )
}
