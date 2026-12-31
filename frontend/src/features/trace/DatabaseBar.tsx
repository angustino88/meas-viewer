import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Attachment, BetterDatabase, Group, SuggestedDatabase } from '../../api/types'
import { busOf, CAN, channelName, ETHERNET } from '../../shared/buses'
import { formatCount } from '../../shared/format'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { forgetMissing } from '../analysis/events'
import { addressOf } from '../databases/address'
import { spaceOf } from '../spaces/spaces'
import { forgetResults, reloadGroups } from '../workspace/groups'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { ACCEPT_DATABASES, byFit, reasonFor, refuse, wanted } from './databases'

/** Asks again while files of the library are still read for the first time. */
const fitting = (id: string) => ({ queryKey: ['fitting', id], queryFn: () => api.fittingDatabases(id), refetchInterval: (q: { state: { data?: { complete: boolean } } }) => (q.state.data?.complete === false ? 500 : false) })

const attachAll = async (id: string, files: SuggestedDatabase[]) => { for (const x of files) if (!x.attached) await api.attach(id, x.database_id, x.channel, x.cluster) }

export function DatabaseBar({ measurementId, mine }: { measurementId: string; mine: boolean }) {
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const attachments = useQuery({ queryKey: ['attachments', measurementId], queryFn: () => api.attachments(measurementId) })

  async function refresh() {
    await Promise.all([
      client.invalidateQueries({ queryKey: ['attachments', measurementId] }),
      client.invalidateQueries({ queryKey: ['fitting', measurementId] }),
      client.invalidateQueries({ queryKey: ['channels', measurementId] }),
      client.invalidateQueries({ queryKey: ['frames', measurementId] }),
      client.invalidateQueries({ queryKey: ['bus', measurementId] }), // for the message names
    ])
    const groups = client.getQueryData<Group[]>(['channels', measurementId]) ?? []
    useWorkspace.getState().removeGroups(new Set(groups.map((g) => g.id)))
    forgetMissing(groups)
    // Another recording can get this file by itself when it is opened, so it must be asked again.
    client.removeQueries({ type: 'inactive', predicate: ({ queryKey: [kind, id] }) => ['measurement', 'channels', 'attachments', 'fitting', 'frames', 'bus'].includes(String(kind)) && id !== measurementId })
  }
  const detach = useMutation({
    mutationFn: (a: Attachment) => api.detach(measurementId, a.id),
    onSuccess: (_, a) => refuse(measurementId, [{ ...a, channel: a.can_channel }]),
    onSettled: refresh,
  })
  const fits = useQuery({ ...fitting(measurementId), enabled: mine })
  const [, redraw] = useState(0)
  const suggested = mine ? wanted(measurementId, fits.data?.suggested ?? []) : []
  const attach = useMutation({ mutationFn: (files: SuggestedDatabase[]) => attachAll(measurementId, files), onSettled: refresh })
  const better = mine ? wanted(measurementId, fits.data?.replacements ?? []) : []
  const replace = useMutation({
    mutationFn: (x: BetterDatabase) => api.replaceDatabase(measurementId, x.attachment_id, x),
    onSuccess: async (_, x) => {
      const drawn = () => Object.values(useWorkspace.getState().signals).filter((s) => !s.recording)
      const before = drawn()
      await refresh()
      await reloadGroups(measurementId) // the same signals, with other units and texts
      void forgetResults(measurementId)
      const now = new Set(drawn().map((s) => s.id))
      const lost = before.filter((s) => !now.has(s.id)).map((s) => s.name)
      if (lost.length) useLayout.setState({ notice: `${x.filename} does not have these signals, so they are no longer in the graph: ${lost.slice(0, 8).join(', ')}${lost.length > 8 ? ' …' : ''}.` })
    },
    onError: refresh,
  })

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
          {mine && <IconButton icon="close" label={`Detach ${a.filename}`} onClick={() => detach.mutate(a)} />}
          {a.same_as && <span className="same-as muted small" title={`${a.filename} was on ${channelName(a.can_channel)} in ${a.same_as} too, and its messages fit. Detach it if it is not the right one: then new recordings do not get it by themselves any more.`}>Attached automatically, as in {a.same_as}</span>}
          {a.warnings.map((w) => <Notice key={w} tone="warning">{w}</Notice>)}
          {a.matched_messages === 0 && !a.warnings.length && (
            <Notice tone="warning">No message of this file is on {channelName(a.can_channel)}. Is it the right channel?</Notice>
          )}
          {better.filter((x) => x.attachment_id === a.id).map((x) => (
            <div key={x.database_id} className="better-database small">
              <p><b>{x.filename}</b>{x.filename === a.filename && `, uploaded on ${new Date(x.created_at).toLocaleDateString()},`} {reasonFor(x)}</p>
              <button type="button" className="small" title="Signals with the same names stay in the graph" disabled={replace.isPending} onClick={() => replace.mutate(x)}>{replace.isPending ? 'Replacing…' : 'Replace'}</button>
              <a className="link" target="_blank" rel="noreferrer" href={addressOf({ space: spaceOf(measurementId), first: { id: a.database_id, cluster: a.cluster }, second: { id: x.database_id, cluster: x.cluster }, overview: false, node: null, pairs: null })}>Compare <Icon name="outside" /></a>
              <IconButton icon="close" label={`Keep ${a.filename} for this recording`} onClick={() => { refuse(measurementId, [x]); redraw((n) => n + 1) }} />
            </div>
          ))}
        </div>
      ))}
      {suggested.length > 0 && !open && (
        <div className="suggested-databases">
          <p className="small"><b>{suggested.length === 1 ? 'This file fits' : 'These files fit'}</b> <IconButton icon="close" label="Do not suggest this for this recording" onClick={() => { refuse(measurementId, suggested); redraw((n) => n + 1) }} /></p>
          {suggested.map((x) => (
            <div key={`${x.channel}/${x.database_id}/${x.cluster}`} className="attachment">
              <span className="name" title={x.cluster ? `Bus ${x.cluster} of ${x.filename}` : x.filename}>{x.cluster ? `${x.cluster}: ${x.filename}` : x.filename}</span>
              <span className="tag">{x.channel_name}</span>
              <span className="known muted small" title={`${x.filename} knows ${x.known} of the ${x.identifiers} IDs on ${x.channel_name}`}>{x.known} of {x.identifiers} IDs</span>
              {suggested.length > 1 && <button type="button" className="small" disabled={attach.isPending} aria-label={`Attach ${x.filename} to ${x.channel_name}`} onClick={() => attach.mutate([x])}>Attach</button>}
              {x.used_in && <span className="same-as muted small" title={x.used_in}>Also used in {x.used_in}</span>}
              {x.same.length > 0 && <span className="same-files muted small">Fits just as well: {x.same.join(', ')}. To choose it, click <b>Attach file</b>.</span>}
            </div>
          ))}
          <button type="button" className="primary" disabled={attach.isPending} onClick={() => attach.mutate(suggested)}>{attach.isPending ? 'Attaching…' : suggested.length === 1 ? 'Attach this file' : 'Attach all'}</button>
        </div>
      )}
      {open && <AttachForm measurementId={measurementId} onChange={refresh} onDone={() => setOpen(false)} />}
      {[detach.error, attach.error, replace.error].map((x, i) => x && <Notice key={i} tone="error">{x.message}</Notice>)}
    </div>
  )
}

function AttachForm({ measurementId, onChange, onDone }: { measurementId: string; onChange: () => Promise<void>; onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  const [channel, setChannel] = useState<number | null>(null) // null: where the file fits
  const channels = useQuery({ queryKey: ['can-channels', measurementId], queryFn: () => api.canChannels(measurementId) })
  const workspace = spaceOf(measurementId)
  const databases = useQuery({ queryKey: ['databases', workspace], queryFn: () => api.databases(workspace) })
  const fits = useQuery(fitting(measurementId))
  // What is in a frame of Ethernet has a channel of its own, and only that is described by a file.
  const usable = channels.data?.filter((c) => busOf(c.channel) !== ETHERNET)
  // With a single channel there is nothing to find.
  const chosen = usable?.length === 1 ? usable[0]!.channel : channel
  const choices = byFit(chosen, usable?.map((c) => c.channel) ?? [], databases.data ?? [], fits.data?.fits)
  const canOnly = chosen === null || busOf(chosen) === CAN

  /** To the channel that somebody has chosen, or to the ones with their messages. */
  async function put(id: string, name: string, cluster: string) {
    if (chosen !== null) return void await api.attach(measurementId, id, chosen, cluster)
    const found = await api.fittingDatabases(measurementId, [id])
    // One bus of a file goes to one channel. A whole file can be for several.
    const [best] = found.fits.filter((f) => f.cluster === cluster).sort((a, b) => b.known - a.known)
    if (cluster && best) return void await api.attach(measurementId, id, best.channel, cluster)
    if (cluster || !found.suggested.length) throw new Error(`No channel has messages of ${name}. To attach it anyway, choose the channel first. The file is in the library.`)
    if (found.suggested.every((x) => x.attached)) throw new Error(`${name} is already attached to the channel where it fits.`)
    await attachAll(measurementId, found.suggested)
  }
  const attach = useMutation({
    mutationFn: async (source: File[] | { id: string; cluster: string }) => {
      if (!Array.isArray(source)) return put(source.id, databases.data?.find((x) => x.id === source.id)?.filename ?? 'this file', source.cluster)
      const problems: string[] = []
      for (const file of source) {
        try { await put((await api.uploadDatabase(workspace, file)).id, file.name, '') } catch (e) { problems.push(source.length > 1 && !(e as Error).message.includes(file.name) ? `${file.name}: ${(e as Error).message}` : (e as Error).message) }
      }
      if (problems.length) throw new Error(problems.join(' '))
    },
    onSuccess: onDone,
    // Some of several files can be attached although another one had a problem.
    onSettled: () => Promise.all([client.invalidateQueries({ queryKey: ['databases'] }), onChange()]),
  })

  if (usable && !usable.length) return <p className="muted small">The Ethernet frames of this recording contain no PDUs with a header ID and no SOME/IP messages, so there is nothing that a file could describe.</p>
  return (
    <div className="attach-form">
      <label>Channel
        <select value={chosen ?? ''} onChange={(e) => setChannel(e.target.value ? Number(e.target.value) : null)}>
          {usable?.length !== 1 && <option value="">Automatic, where it fits</option>}
          {usable?.map((c) => (
            <option key={c.channel} value={c.channel}>{c.name} ({formatCount(c.frames)} frames)</option>
          ))}
        </select>
      </label>
      <button type="button" className="primary" disabled={attach.isPending || !usable} onClick={() => input.current?.click()}>{canOnly ? 'Choose DBC, ARXML, KCD or SYM files' : 'Choose ARXML file'}</button>
      <input ref={input} type="file" multiple accept={canOnly ? ACCEPT_DATABASES : '.arxml'} hidden onChange={(e) => { const files = [...(e.target.files ?? [])]; e.target.value = ''; if (files.length) attach.mutate(files) }} />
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
