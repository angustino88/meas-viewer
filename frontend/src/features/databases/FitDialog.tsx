import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import { idText } from '../../shared/buses'
import { formatCount } from '../../shared/format'
import { Dialog, Notice, Spinner } from '../../shared/ui'
import type { BusChoice } from '../trace/databases'
import { verdict } from './compare'
import { type Recording, RecordingChoice } from './RecordingChoice'

const WHAT = { id: 'ID', length: 'Length (bytes)', cycle_ms: 'Cycle time (ms)' }

/** Which of the two files describes a recording better. */
export function FitDialog({ open, onClose, first, second, names, space, recording, setRecording }: { open: boolean; onClose: () => void; first: BusChoice; second: BusChoice; names: [string, string]; space: string; recording: Recording; setRecording: (to: Recording) => void }) {
  const fit = useQuery({
    queryKey: ['database-fit', recording.id, recording.channel, first.id, first.cluster, second.id, second.cluster],
    queryFn: () => api.fitRecording(recording.id, first, second, recording.channel), enabled: open && !!recording.id, staleTime: Infinity,
  })
  const share = (n: number, all: number) => `${formatCount(n)} of ${formatCount(all)}`
  const found = fit.data
  return (
    <Dialog title="Check with a recording" open={open} onClose={onClose} className="fit-dialog">
      <p>The frames of a recording show which of the two files was used in the vehicle.</p>
      <div className="database-tools">
        <RecordingChoice space={space} value={recording} set={setRecording} channels={found?.channels} channel={found?.channel} />
        {fit.isFetching && <Spinner label="Comparing with the frames" />}
      </div>
      {fit.error && <Notice tone="error">{fit.error.message}</Notice>}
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
          <p className="muted small">Another factor, unit or name cannot be seen in this way. The tab <b>Values</b> of a message shows how each file decodes the frames.</p>
        </>
      )}
    </Dialog>
  )
}
