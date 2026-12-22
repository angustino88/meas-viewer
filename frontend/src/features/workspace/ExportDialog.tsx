import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import { formatSeconds } from '../../shared/format'
import { Dialog } from '../../shared/ui'
import { useLayout } from './shortcuts'
import { type Range, useWorkspace } from './store'

/** Writes the original samples of the drawn signals into a file. */
export function ExportDialog({ measurementId }: { measurementId: string }) {
  const open = useLayout((s) => s.exporting)
  const close = () => useLayout.setState({ exporting: false })
  return <Dialog title="Write signals to a file" open={open} onClose={close} className="export-dialog"><Form measurementId={measurementId} done={close} /></Dialog>
}

function save(blob: Blob, name: string) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000)
}

function Form({ measurementId, done }: { measurementId: string; done: () => void }) {
  const { panes, selected, view, full, probes } = useWorkspace.getState()
  const all = panes.flatMap((p) => p.signals)
  const [only, setOnly] = useState(selected.length > 1) // a single one is mostly just the last one clicked
  const [format, setFormat] = useState<'csv' | 'mf4'>('csv')
  const [range, setRange] = useState<'view' | 'probes' | 'full'>('view')
  const [raster, setRaster] = useState('')
  const ranges: Record<typeof range, Range> = {
    view: view!, full: full!, probes: { start: Math.min(probes!.p1, probes!.p2), end: Math.max(probes!.p1, probes!.p2) },
  }
  const { start, end } = ranges[range]
  const ms = raster.trim() ? Number(raster.replace(',', '.')) : null
  const problem = format === 'csv' && ms !== null && !(ms >= 0.001) ? 'The raster must be at least 0.001 ms.' : null

  const write = useMutation({
    mutationFn: () => api.exportSignals(measurementId, {
      signal_ids: only ? selected : all, start_ns: start, end_ns: end, format, raster_ns: format === 'csv' && ms !== null ? Math.round(ms * 1e6) : null,
    }),
    onSuccess: ({ blob, name }) => { save(blob, name); done() },
  })
  function submit(e: FormEvent) {
    e.preventDefault()
    if (!problem) write.mutate()
  }
  const Choice = <T extends string>({ value, now, set, children }: { value: T; now: T; set: (v: T) => void; children: React.ReactNode }) => (
    <button type="button" aria-pressed={value === now} onClick={() => set(value)}>{children}</button>
  )
  return (
    <form onSubmit={submit}>
      <div className="form-row"><span>Signals</span>
        <div className="segmented" role="group" aria-label="Signals">
          <button type="button" aria-pressed={only} disabled={!selected.length} onClick={() => setOnly(true)}>Selected ({selected.length})</button>
          <button type="button" aria-pressed={!only} onClick={() => setOnly(false)}>All in the graph ({all.length})</button>
        </div>
      </div>
      <div className="form-row"><span>Time</span>
        <div>
          <div className="segmented" role="group" aria-label="Time">
            {Choice({ value: 'view', now: range, set: setRange, children: 'Visible' })}
            {Choice({ value: 'probes', now: range, set: setRange, children: 'P1 to P2' })}
            {Choice({ value: 'full', now: range, set: setRange, children: 'Whole recording' })}
          </div>
          <p className="muted small">{formatSeconds(start, 3)} s to {formatSeconds(end, 3)} s</p>
        </div>
      </div>
      <div className="form-row"><span>File</span>
        <div>
          <div className="segmented" role="group" aria-label="File">
            {Choice({ value: 'csv', now: format, set: setFormat, children: 'CSV' })}
            {Choice({ value: 'mf4', now: format, set: setFormat, children: 'MF4' })}
          </div>
          <p className="muted small">{format === 'csv' ? 'For Excel and scripts. States are written as numbers.' : 'For CANape and other tools, with units and the names of states.'}</p>
        </div>
      </div>
      {format === 'csv' && (
        <label className="form-row"><span>Raster</span>
          <div>
            <span className="inline"><input inputMode="decimal" value={raster} placeholder="every sample" onChange={(e) => setRaster(e.target.value)} /> ms</span>
            <p className="muted small">{ms === null ? 'One row for every recorded time. Cells are empty where a signal has no sample.' : 'One row for every step. Each cell holds the last sample.'}</p>
          </div>
        </label>
      )}
      <footer>
        <span className="error-text" role="alert">{problem ?? write.error?.message}</span>
        <button type="submit" className="primary" disabled={write.isPending || !!problem}>{write.isPending ? 'Writing the file' : 'Download'}</button>
      </footer>
    </form>
  )
}
