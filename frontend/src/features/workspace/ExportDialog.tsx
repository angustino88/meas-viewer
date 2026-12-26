import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Group } from '../../api/types'
import { download } from '../../shared/download'
import { formatSeconds } from '../../shared/format'
import { Dialog } from '../../shared/ui'
import { useLayout } from './shortcuts'
import { signalFileName, writeSignals } from './signalFile'
import { lockedIn, type Range, useWorkspace } from './store'

interface Props { measurementId: string; filename: string; groups: Group[] }

/** Writes the original samples of the drawn signals into a file, or only which signals they are. */
export function ExportDialog(props: Props) {
  const open = useLayout((s) => s.exporting)
  const close = () => useLayout.setState({ exporting: false })
  return <Dialog title="Export signals" open={open} onClose={close} className="export-dialog"><Form {...props} done={close} /></Dialog>
}

const ABOUT = {
  csv: 'The samples, for Excel and scripts. States are written as numbers.',
  mf4: 'The samples, for CANape and other tools, with units and the names of states.',
  list: 'Which signals they are, with their lanes, colors and formulas, but no samples. Import opens it with any other recording.',
}

function Form({ measurementId, filename, groups, done }: Props & { done: () => void }) {
  const { panes, selected: allSelected, view, full, probes, probeCount, signals, compared, duration, most } = useWorkspace.getState()
  const locked = lockedIn({ panes, most })
  const drawn = panes.flatMap((p) => p.signals)
  // One file holds one recording. The times in it are those of the recording, not of the graph.
  const recordings = [{ id: null, letter: 'A', filename, offset: 0, duration }, ...compared].filter((r) => drawn.some((id) => signals[id]!.recording === r.id))
  const [letter, setLetter] = useState(recordings[0]!.letter)
  const from = recordings.find((r) => r.letter === letter)!
  const [format, setFormat] = useState<'csv' | 'mf4' | 'list'>('csv')
  // A list has no samples, so it can name those that are locked too.
  const own = (id: string) => signals[id]!.recording === from.id && (format === 'list' || !locked.has(id))
  const [all, selected] = [drawn.filter(own), allSelected.filter(own)]
  const [several, setOnly] = useState(selected.length > 1) // a single one is mostly just the last one clicked
  const only = several && selected.length > 0
  const [range, setRange] = useState<'view' | 'probes' | 'full'>('view')
  const [raster, setRaster] = useState('')
  const ranges: Record<typeof range, Range> = {
    view: view!, full: full!, probes: { start: Math.min(probes!.p1, probes!.p2), end: Math.max(probes!.p1, probes!.p2) },
  }
  const { start, end } = range === 'full' && from.duration ? { start: 0, end: from.duration }
    : { start: ranges[range].start - from.offset, end: ranges[range].end - from.offset }
  const ms = raster.trim() ? Number(raster.replace(',', '.')) : null
  const problem = format === 'csv' && ms !== null && !(ms >= 0.001) ? 'The raster must be at least 0.001 ms.' : null

  const write = useMutation({
    mutationFn: async () => {
      const signal_ids = only ? selected : all
      if (format === 'list') return { blob: new Blob([writeSignals(signal_ids, groups)], { type: 'application/json' }), name: signalFileName(from.filename) }
      return api.exportSignals(from.id ?? measurementId, { signal_ids, start_ns: start, end_ns: end, format, raster_ns: format === 'csv' && ms !== null ? Math.round(ms * 1e6) : null })
    },
    onSuccess: ({ blob, name }) => { download(blob, name); done() },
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
      {compared.length > 0 && (
        <div className="form-row"><span>Recording</span>
          <div>
            <div className="segmented" role="group" aria-label="Recording">
              {recordings.map((r) => <button key={r.letter} type="button" aria-pressed={r === from} onClick={() => setLetter(r.letter)}>{r.letter}</button>)}
            </div>
            <p className="muted small">{from.filename}{from.offset !== 0 && ', with its own times'}</p>
          </div>
        </div>
      )}
      <div className="form-row"><span>Signals</span>
        <div className="segmented" role="group" aria-label="Signals">
          <button type="button" aria-pressed={only} disabled={!selected.length} onClick={() => setOnly(true)}>Selected ({selected.length})</button>
          <button type="button" aria-pressed={!only} onClick={() => setOnly(false)}>All in the graph ({all.length})</button>
        </div>
      </div>
      <div className="form-row"><span>File</span>
        <div>
          <div className="segmented" role="group" aria-label="File">
            {Choice({ value: 'csv', now: format, set: setFormat, children: 'CSV' })}
            {Choice({ value: 'mf4', now: format, set: setFormat, children: 'MF4' })}
            {Choice({ value: 'list', now: format, set: setFormat, children: 'Signal list' })}
          </div>
          <p className="muted small">{ABOUT[format]}</p>
        </div>
      </div>
      {format !== 'list' && (
        <div className="form-row"><span>Time</span>
          <div>
            <div className="segmented" role="group" aria-label="Time">
              {Choice({ value: 'view', now: range, set: setRange, children: 'Visible' })}
              {probeCount === 2 && Choice({ value: 'probes', now: range, set: setRange, children: 'P1 to P2' })}
              {Choice({ value: 'full', now: range, set: setRange, children: 'Whole recording' })}
            </div>
            <p className="muted small">{formatSeconds(start, 3)} s to {formatSeconds(end, 3)} s</p>
          </div>
        </div>
      )}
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
        <button type="submit" className="primary" disabled={write.isPending || !!problem || !all.length}>{write.isPending ? 'Writing the file' : 'Download'}</button>
      </footer>
    </form>
  )
}
