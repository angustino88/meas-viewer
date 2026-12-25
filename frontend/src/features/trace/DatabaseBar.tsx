import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Group } from '../../api/types'
import { busOf, CAN, channelName, ETHERNET } from '../../shared/buses'
import { formatCount } from '../../shared/format'
import { IconButton, Notice, Spinner } from '../../shared/ui'
import { forgetMissing } from '../analysis/events'
import { spaceOf } from '../spaces/spaces'
import { useWorkspace } from '../workspace/store'
import { ACCEPT_DATABASES, choicesFor } from './databases'

export function DatabaseBar({ measurementId, mine }: { measurementId: string; mine: boolean }) {
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const attachments = useQuery({ queryKey: ['attachments', measurementId], queryFn: () => api.attachments(measurementId) })

  async function refresh() {
    await Promise.all([
      client.invalidateQueries({ queryKey: ['attachments', measurementId] }),
      client.invalidateQueries({ queryKey: ['channels', measurementId] }),
      client.invalidateQueries({ queryKey: ['frames', measurementId] }),
      client.invalidateQueries({ queryKey: ['bus', measurementId] }), // for the message names
    ])
    const groups = client.getQueryData<Group[]>(['channels', measurementId]) ?? []
    useWorkspace.getState().removeGroups(new Set(groups.map((g) => g.id)))
    forgetMissing(groups)
    // Another recording can get this file by itself when it is opened, so it must be asked again.
    client.removeQueries({ type: 'inactive', predicate: ({ queryKey: [kind, id] }) => ['measurement', 'channels', 'attachments', 'frames', 'bus'].includes(String(kind)) && id !== measurementId })
  }
  const detach = useMutation({ mutationFn: (id: string) => api.detach(measurementId, id), onSettled: refresh })

  return (
    <div className="databases">
      <div className="databases-head">
        <h2>DBC and ARXML</h2>
        {mine && <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? 'Close' : 'Attach file'}</button>}
      </div>
      {attachments.data?.map((a) => (
        <div key={a.id} className="attachment">
          <span className="tag">{channelName(a.can_channel)}</span>
          <span className="name" title={a.cluster ? `Bus ${a.cluster} of ${a.filename}` : a.filename}>{a.cluster ? `${a.cluster}: ${a.filename}` : a.filename}</span>
          {a.j1939 && <span className="tag">J1939</span>}
          <span className="muted small" title="Messages of this file that are in the recording">{a.matched_messages}/{a.message_count}</span>
          {mine && <IconButton icon="close" label={`Detach ${a.filename}`} onClick={() => detach.mutate(a.id)} />}
          {a.same_as && <span className="same-as muted small" title={`${a.filename} was on ${channelName(a.can_channel)} in ${a.same_as} too, and its messages fit. Detach it if it is not the right one: then new recordings do not get it by themselves any more.`}>Attached automatically, as in {a.same_as}</span>}
          {a.warnings.map((w) => <Notice key={w} tone="warning">{w}</Notice>)}
          {a.matched_messages === 0 && !a.warnings.length && (
            <Notice tone="warning">No message of this file is on {channelName(a.can_channel)}. Is it the right channel?</Notice>
          )}
        </div>
      ))}
      {open && <AttachForm measurementId={measurementId} onDone={() => { setOpen(false); refresh() }} />}
      {detach.error && <Notice tone="error">{detach.error.message}</Notice>}
    </div>
  )
}

function AttachForm({ measurementId, onDone }: { measurementId: string; onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  const [channel, setChannel] = useState<number | null>(null)
  const channels = useQuery({ queryKey: ['can-channels', measurementId], queryFn: () => api.canChannels(measurementId) })
  const workspace = spaceOf(measurementId)
  const databases = useQuery({ queryKey: ['databases', workspace], queryFn: () => api.databases(workspace) })
  // What is in a frame of Ethernet has a channel of its own, and only that is described by a file.
  const usable = channels.data?.filter((c) => busOf(c.channel) !== ETHERNET)
  const chosen = channel ?? usable?.[0]?.channel ?? 1
  const choices = choicesFor(chosen, databases.data ?? [])

  const attach = useMutation({
    mutationFn: async (source: File | { id: string; cluster: string }) => {
      const { id, cluster } = source instanceof File ? { id: (await api.uploadDatabase(workspace, source)).id, cluster: '' } : source
      await api.attach(measurementId, id, chosen, cluster)
    },
    onSuccess: onDone,
    onSettled: () => client.invalidateQueries({ queryKey: ['databases'] }),
  })

  if (usable && !usable.length) return <p className="muted small">The Ethernet frames of this recording contain no PDUs with a header ID and no SOME/IP messages, so there is nothing that a file could describe.</p>
  return (
    <div className="attach-form">
      <label>Channel
        <select value={chosen} onChange={(e) => setChannel(Number(e.target.value))}>
          {usable?.map((c) => (
            <option key={c.channel} value={c.channel}>{c.name} ({formatCount(c.frames)} frames)</option>
          ))}
        </select>
      </label>
      <button type="button" className="primary" disabled={attach.isPending} onClick={() => input.current?.click()}>{busOf(chosen) === CAN ? 'Choose DBC, ARXML, KCD or SYM file' : 'Choose ARXML file'}</button>
      <input ref={input} type="file" accept={busOf(chosen) === CAN ? ACCEPT_DATABASES : '.arxml'} hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) attach.mutate(f) }} />
      {choices.length > 0 && (
        <label>or use one from the server
          <select value="" disabled={attach.isPending} onChange={(e) => attach.mutate(choices[Number(e.target.value)]!)}>
            <option value="" disabled>Select a file</option>
            {choices.map((c, i) => <option key={`${c.id}/${c.cluster}`} value={i}>{c.label}</option>)}
          </select>
        </label>
      )}
      {attach.isPending && <Spinner label="Reading the file" />}
      {attach.error && <Notice tone="error">{attach.error.message}</Notice>}
    </div>
  )
}
