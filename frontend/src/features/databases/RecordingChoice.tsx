import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'

/** The recording that both files are tried with. All parts of a comparison use the same one. */
export interface Recording { id: string; channel: number | null }

export function RecordingChoice({ space, value, set, channels, channel }: { space: string; value: Recording; set: (to: Recording) => void; channels?: { channel: number; name: string }[]; channel?: number }) {
  const list = useQuery({ queryKey: ['measurements'], queryFn: () => api.measurements(null) })
  const recordings = (list.data ?? []).filter((m) => m.workspace_id === space && m.status === 'READY' && m.frame_count)
  if (list.data && !recordings.length) return <span className="muted">There is no recording of a bus in this workspace.</span>
  return (
    <>
      <label className="inline">Recording
        <select value={value.id} onChange={(e) => set({ id: e.target.value, channel: null })}>
          <option value="">Choose a recording</option>
          {recordings.map((m) => <option key={m.id} value={m.id}>{m.filename}</option>)}
        </select>
      </label>
      {channels && channels.length > 1 && (
        <label className="inline">Channel
          <select value={channel} onChange={(e) => set({ ...value, channel: Number(e.target.value) })}>
            {channels.map((c) => <option key={c.channel} value={c.channel}>{c.name}</option>)}
          </select>
        </label>
      )}
    </>
  )
}
