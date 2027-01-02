import { useMutation } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import { api } from '../../api/client'
import type { FramesExport, Measurement, TraceFilter, TraceSort } from '../../api/types'
import { busOf, CAN } from '../../shared/buses'
import { download } from '../../shared/download'
import { formatCount, formatSeconds } from '../../shared/format'
import { Dialog } from '../../shared/ui'
import { zoneOf } from '../workspace/compare'
import { useWorkspace } from '../workspace/store'
import { pickedCount, type Rows } from './picked'

interface Props { m: Measurement; filter: TraceFilter; sort: TraceSort; rows: Rows; total: number; channels: number[] }

/** Writes frames of the trace into a file: the selected rows, or all that the filter leaves. */
export function ExportFrames({ open, onClose, ...props }: Props & { open: boolean; onClose: () => void }) {
  return <Dialog title="Export frames" open={open} onClose={onClose} className="export-dialog">{open && <Form {...props} done={onClose} />}</Dialog>
}

const ABOUT = {
  csv: 'One row for each frame, for Excel and scripts.',
  blf: 'A log for CANoe, CANalyzer and other tools, with the original times.',
  asc: 'The same as text. Its times have microseconds.',
}

function Form({ m, filter, sort, rows, total, channels, done }: Props & { done: () => void }) {
  const { probes, probeCount } = useWorkspace.getState()
  const picked = pickedCount(rows)
  const [what, setWhat] = useState<'picked' | 'probes' | 'all'>(picked > 1 ? 'picked' : 'all')
  const [format, setFormat] = useState<FramesExport['format']>('csv')
  const [start, end] = probes ? [Math.min(probes.p1, probes.p2), Math.max(probes.p1, probes.p2)] : [0, 0]
  const write = useMutation({
    mutationFn: () => api.exportFrames(m.id, filter, sort, { format, rows: what === 'picked' ? rows : null, start_ns: what === 'probes' ? start : null, end_ns: what === 'probes' ? end : null, zone_minutes: zoneOf(m) }),
    onSuccess: ({ blob, name }) => { download(blob, name); done() },
  })
  const choice = <T extends string>(value: T, now: T, set: (v: T) => void, children: ReactNode, disabled = false) => (
    <button type="button" aria-pressed={value === now} disabled={disabled} onClick={() => set(value)}>{children}</button>
  )
  const others = channels.some((c) => busOf(c) !== CAN)
  return (
    <form onSubmit={(e) => { e.preventDefault(); write.mutate() }}>
      <div className="form-row"><span>Frames</span>
        <div>
          <div className="segmented" role="group" aria-label="Frames">
            {choice('picked', what, setWhat, `Selected (${formatCount(picked)})`, !picked)}
            {probeCount === 2 && choice('probes', what, setWhat, 'P1 to P2')}
            {choice('all', what, setWhat, `All in the trace (${formatCount(total)})`)}
          </div>
          <p className="muted small">{what === 'probes' && `${formatSeconds(start, 3)} s to ${formatSeconds(end, 3)} s. `}{what === 'picked' ? 'In the order of the recording.' : 'Only frames that pass the filter of the trace.'}</p>
        </div>
      </div>
      <div className="form-row"><span>File</span>
        <div>
          <div className="segmented" role="group" aria-label="File">
            {choice('csv', format, setFormat, 'CSV')}
            {choice('blf', format, setFormat, 'BLF')}
            {choice('asc', format, setFormat, 'ASC')}
          </div>
          <p className="muted small">{ABOUT[format]}{others && format !== 'csv' && ' Only the frames of CAN are in it.'}</p>
        </div>
      </div>
      <footer>
        <span className="error-text" role="alert">{write.error?.message}</span>
        <button type="submit" className="primary" disabled={write.isPending || (what !== 'picked' && !total)}>{write.isPending ? 'Writing the file' : 'Download'}</button>
      </footer>
    </form>
  )
}
