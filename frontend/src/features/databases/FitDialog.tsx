import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import { idText } from '../../shared/buses'
import { formatCount } from '../../shared/format'
import { Dialog, Notice, Spinner } from '../../shared/ui'
import type { BusChoice } from '../trace/databases'
import { verdict } from './compare'

const WHAT = { id: 'ID', length: 'Length (bytes)', cycle_ms: 'Cycle time (ms)' }

/** Which of the two files describes a recording better. */
export function FitDialog({ open, onClose, first, second, names, space }: { open: boolean; onClose: () => void; first: BusChoice; second: BusChoice; names: [string, string]; space: string }) {
  const list = useQuery({ queryKey: ['measurements'], queryFn: () => api.measurements(null), enabled: open })
  const [recording, setRecording] = useState('')
  const [channel, setChannel] = useState<number | null>(null)
  const recordings = (list.data ?? []).filter((m) => m.workspace_id === space && m.status === 'READY' && m.frame_count)
  const fit = useQuery({
    queryKey: ['database-fit', recording, channel, first.id, first.cluster, second.id, second.cluster],
    queryFn: () => api.fitRecording(recording, first, second, channel), enabled: open && !!recording, staleTime: Infinity,
  })
  const share = (n: number, all: number) => `${formatCount(n)} of ${formatCount(all)}`
  const found = fit.data
  return (
    <Dialog title="Check with a recording" open={open} onClose={onClose} className="fit-dialog">
      <p>The frames of a recording say which of the two files the car really had.</p>
      <div className="database-tools">
        <label className="inline">Recording
          <select value={recording} onChange={(e) => { setRecording(e.target.value); setChannel(null) }}>
            <option value="">Choose a recording</option>
            {recordings.map((m) => <option key={m.id} value={m.id}>{m.filename}</option>)}
          </select>
        </label>
        {found && found.channels.length > 1 && (
          <label className="inline">Channel
            <select value={found.channel} onChange={(e) => setChannel(Number(e.target.value))}>
              {found.channels.map((c) => <option key={c.channel} value={c.channel}>{c.name}</option>)}
            </select>
          </label>
        )}
        {fit.isFetching && <Spinner label="Comparing with the frames" />}
      </div>
      {(fit.error ?? list.error) && <Notice tone="error">{(fit.error ?? list.error)!.message}</Notice>}
      {list.data && !recordings.length && <p className="muted">There is no recording of a bus in this workspace.</p>}
      {found && (
        <>
          <p role="status"><b>{verdict(found, names)}</b></p>
          <table className="data-table">
            <thead><tr><th>File</th><th className="right">Known IDs</th><th className="right">Known frames</th><th className="right">Only this one fits</th></tr></thead>
            <tbody>
              {(['before', 'after'] as const).map((side, i) => (
                <tr key={side}><td>{names[i]}</td><td className="right">{share(found[side].identifiers, found.identifiers)}</td><td className="right">{share(found[side].frames, found.frames)}</td><td className="right">{formatCount(found[side].signs)}</td></tr>
              ))}
            </tbody>
          </table>
          {found.signs.length > 0 && (
            <div className="table-scroll">
              <table className="data-table">
                <thead><tr><th>ID</th><th>Message</th><th>What</th><th className="right">Recorded</th><th className="right" title={names[0]}>{names[0]}</th><th className="right" title={names[1]}>{names[1]}</th></tr></thead>
                <tbody>
                  {found.signs.map((x, i) => {
                    const cell = (side: 'before' | 'after') => {
                      const text = x.what === 'id' ? (x.fits === side ? 'Known' : 'Unknown') : formatCount(x[side]!)
                      return <td className="right">{x.fits === side ? <b>{text} ✓</b> : <span className="muted">{text}</span>}</td>
                    }
                    return <tr key={i}><td>{idText({ channel: found.channel, can_id: x.id, extended: x.extended })}</td><td>{x.message}</td><td>{WHAT[x.what]}</td><td className="right">{x.recorded === null ? 'Sent' : formatCount(x.recorded)}</td>{cell('before')}{cell('after')}</tr>
                  })}
                </tbody>
              </table>
            </div>
          )}
          <p className="muted small">Another factor, unit or name cannot be seen in the frames.</p>
        </>
      )}
    </Dialog>
  )
}
