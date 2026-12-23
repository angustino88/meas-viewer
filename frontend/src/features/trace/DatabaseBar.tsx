import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Group } from '../../api/types'
import { formatCount } from '../../shared/format'
import { IconButton, Notice, Spinner } from '../../shared/ui'
import { forgetMissing } from '../analysis/events'
import { spaceOf } from '../spaces/spaces'
import { useWorkspace } from '../workspace/store'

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
    // Another recording can get this DBC by itself when it is opened, so it must be asked again.
    client.removeQueries({ type: 'inactive', predicate: ({ queryKey: [kind, id] }) => ['measurement', 'channels', 'attachments', 'frames', 'bus'].includes(String(kind)) && id !== measurementId })
  }
  const detach = useMutation({ mutationFn: (id: string) => api.detach(measurementId, id), onSettled: refresh })

  return (
    <div className="databases">
      <div className="databases-head">
        <h2>DBC files</h2>
        {mine && <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? 'Close' : 'Attach DBC'}</button>}
      </div>
      {attachments.data?.map((a) => (
        <div key={a.id} className="attachment">
          <span className="tag">CAN {a.can_channel}</span>
          <span className="name" title={a.filename}>{a.filename}</span>
          {a.j1939 && <span className="tag">J1939</span>}
          <span className="muted small" title="Messages of this DBC that are in the recording">{a.matched_messages}/{a.message_count}</span>
          {mine && <IconButton icon="close" label={`Detach ${a.filename}`} onClick={() => detach.mutate(a.id)} />}
          {a.same_as && <span className="same-as muted small" title={`${a.filename} was on CAN ${a.can_channel} in ${a.same_as} too, and its messages fit. Detach it if it is not the right one: then new recordings do not get it by themselves any more.`}>Attached automatically, as in {a.same_as}</span>}
          {a.warnings.map((w) => <Notice key={w} tone="warning">{w}</Notice>)}
          {a.matched_messages === 0 && !a.warnings.length && (
            <Notice tone="warning">No message of this DBC is on CAN {a.can_channel}. Is it the right channel?</Notice>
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
  const chosen = channel ?? channels.data?.[0]?.channel ?? 1

  const attach = useMutation({
    mutationFn: async (source: File | string) => {
      const id = typeof source === 'string' ? source : (await api.uploadDatabase(workspace, source)).id
      await api.attach(measurementId, id, chosen)
    },
    onSuccess: onDone,
    onSettled: () => client.invalidateQueries({ queryKey: ['databases'] }),
  })

  return (
    <div className="attach-form">
      <label>CAN channel
        <select value={chosen} onChange={(e) => setChannel(Number(e.target.value))}>
          {channels.data?.map((c) => (
            <option key={c.channel} value={c.channel}>CAN {c.channel} ({formatCount(c.frames)} frames)</option>
          ))}
        </select>
      </label>
      <button type="button" className="primary" disabled={attach.isPending} onClick={() => input.current?.click()}>Choose DBC file</button>
      <input ref={input} type="file" accept=".dbc" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) attach.mutate(f) }} />
      {databases.data && databases.data.length > 0 && (
        <label>or use one from the server
          <select value="" disabled={attach.isPending} onChange={(e) => attach.mutate(e.target.value)}>
            <option value="" disabled>Select a DBC</option>
            {databases.data.map((d) => <option key={d.id} value={d.id}>{d.filename} ({d.message_count} messages)</option>)}
          </select>
        </label>
      )}
      {attach.isPending && <Spinner label="Reading DBC" />}
      {attach.error && <Notice tone="error">{attach.error.message}</Notice>}
    </div>
  )
}
