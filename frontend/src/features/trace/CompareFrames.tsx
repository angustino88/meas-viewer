import { useQueries } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { DecodedValue, Frame, Measurement } from '../../api/types'
import { channelName, idText } from '../../shared/buses'
import { formatSeconds, formatValue } from '../../shared/format'
import { Dialog, Notice, Spinner } from '../../shared/ui'
import { frameType } from './row'
import { FrameBytes } from './TraceRow'
import { differences } from './differences'

/** Two frames next to each other, as in the difference view of CANalyzer. */
export function CompareFrames({ m, frames, onClose }: { m: Measurement; frames: [Frame, Frame] | null; onClose: () => void }) {
  return (
    <Dialog title="Compare two frames" open={!!frames} onClose={onClose} className="compare-frames">
      {frames && <Differences m={m} frames={frames[0].t_ns <= frames[1].t_ns ? frames : [frames[1], frames[0]]} />}
    </Dialog>
  )
}

function Differences({ m, frames }: { m: Measurement; frames: [Frame, Frame] }) {
  const [a, b] = frames
  const [first, second] = useQueries({ queries: frames.map((f) => ({ queryKey: ['frames', m.id, 'signals', f.frame], queryFn: () => api.frameSignals(m.id, f.frame), staleTime: Infinity })) })
  const error = first!.error ?? second!.error
  const rows = first!.data && second!.data ? differences(first!.data, second!.data) : null
  const text = (v: DecodedValue | null) => (v ? v.text ?? formatValue(v.value) : '')
  return (
    <>
      <p>Δt <b>{((b.t_ns - a.t_ns) / 1e6).toFixed(3)} ms</b>. What differs is bold.</p>
      <div className="compare-data">
        {[[a, b], [b, a]].map(([f, other], i) => (
          <section key={i}>
            <h3>{formatSeconds(f!.t_ns)} s</h3>
            <p className="muted small">{[f!.name, f!.error && !f!.can_id ? null : idText(f!), channelName(f!.channel), f!.rx ? 'Rx' : 'Tx', frameType(f!)].filter(Boolean).join(' · ')}</p>
            {f!.data ? <FrameBytes data={f!.data} previous={other!.data} width={8} /> : <p className="muted">No data</p>}
          </section>
        ))}
      </div>
      {error ? <Notice tone="error">{error.message}</Notice> : !rows ? <Spinner label="Decoding" /> : rows.length > 0 && (
        <div className="compare-signals">
          <table className="data-table">
            <thead><tr><th>Signal</th><th className="right">First</th><th className="right">Second</th><th className="right">Difference</th><th>Unit</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.name} className={r.same ? 'same' : 'changed'}>
                  <td>{r.name}</td><td className="right number">{text(r.first)}</td><td className="right number">{text(r.second)}</td>
                  <td className="right number">{r.difference === null ? '' : formatValue(r.difference)}</td><td className="muted">{r.unit}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
