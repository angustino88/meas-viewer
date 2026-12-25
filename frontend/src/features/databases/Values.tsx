import { useQuery } from '@tanstack/react-query'
import { type PointerEvent, useState } from 'react'
import { api } from '../../api/client'
import type { ReadSignal, ReadValues } from '../../api/types'
import { formatCount, formatValue } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import type { BusChoice } from '../trace/databases'
import { linePath, percent } from './compare'
import { type Recording, RecordingChoice } from './RecordingChoice'

interface Props { first: BusChoice; second: BusChoice; numbers: { before: number; after: number }; names: [string, string]; space: string; recording: Recording; setRecording: (to: Recording) => void }

/** What both files make of the same frames: here a wrong factor or place is easy to see. */
export function Values({ first, second, numbers, names, space, recording, setRecording }: Props) {
  const read = useQuery({
    queryKey: ['database-values', recording.id, recording.channel, first.id, first.cluster, numbers.before, second.id, second.cluster, numbers.after],
    queryFn: () => api.readValues(recording.id, first, second, numbers, recording.channel), enabled: !!recording.id, staleTime: Infinity,
  })
  const found = read.data
  const different = found?.signals.filter((s) => !s.same) ?? []
  const same = (found?.signals.length ?? 0) - different.length
  return (
    <div className="read-values">
      <div className="database-tools">
        <RecordingChoice space={space} value={recording} set={setRecording} channels={found?.channels} channel={found?.channel} />
        {read.isFetching && <Spinner label="Reading the frames" />}
        {found && found.frames > 0 && <span className="muted">{formatCount(found.frames)} frames{found.used < found.frames && `, ${formatCount(found.used)} of them are read`}</span>}
      </div>
      {read.error && <Notice tone="error">{read.error.message}</Notice>}
      {!recording.id && <p className="muted">Choose a recording to see what both files make of the same frames.</p>}
      {found && !found.frames && <p className="empty">Neither of the files finds this message in the recording.</p>}
      {found && found.frames > 0 && (
        <>
          {found.known.before !== found.known.after && <p>Only <b>{names[found.known.before ? 0 : 1]}</b> finds these frames by their ID. Below is what each file reads in them.</p>}
          {different.length > 0 && (
            <>
              <div className="curve-legend"><span><i className="before" />{names[0]}</span><span><i className="after" />{names[1]}</span></div>
              <div className="table-scroll">
                <table className="data-table values">
                  <thead><tr><th>Signal</th><th>Over the recording</th><th title={names[0]}>{names[0]}</th><th title={names[1]}>{names[1]}</th></tr></thead>
                  <tbody>{different.map((s) => <Read key={s.after_name} s={s} />)}</tbody>
                </table>
              </div>
            </>
          )}
          <p className="muted">{!different.length ? 'Both files read the same values in all signals that they share.' : same ? `${same} other signal${same === 1 ? ' has' : 's have'} the same values with both files.` : 'No signal has the same values with both files.'}</p>
        </>
      )}
    </div>
  )
}

function Read({ s }: { s: ReadSignal }) {
  const unit = (x: string | null) => (x ? ` ${x}` : '')
  return (
    <tr>
      <td>{s.after_name}{s.before_name !== s.after_name && <div className="muted small">was {s.before_name}</div>}</td>
      <td>{s.curve && <Curve of={s.curve} unit={[unit(s.unit), unit(s.after_unit)]} />}</td>
      <td><Range of={s.before} unit={unit(s.unit)} /></td>
      <td><Range of={s.after} unit={unit(s.after_unit)} /></td>
    </tr>
  )
}

function Range({ of, unit }: { of: ReadValues | null; unit: string }) {
  if (!of) return <span className="muted">Not in these frames</span>
  return (
    <>
      <div>{formatValue(of.minimum, 5)} to {formatValue(of.maximum, 5)}{unit}</div>
      <div className="muted small">Mean {formatValue(of.mean, 5)}</div>
      {!!of.outside && <div className="outside"><Icon name="warning" size={13} />{percent(of.outside)} outside of its limits</div>}
    </>
  )
}

const WIDTH = 230, HEIGHT = 46

function Curve({ of, unit }: { of: NonNullable<ReadSignal['curve']>; unit: [string, string] }) {
  const [at, setAt] = useState<number | null>(null)
  const { seconds, before, after } = of
  const all = [...before, ...after].filter((x) => x !== null)
  const low = Math.min(...all), high = Math.max(...all), start = seconds[0]!, end = seconds.at(-1)!
  const x = (i: number) => (end > start ? ((seconds[i]! - start) / (end - start)) * WIDTH : WIDTH / 2)
  const y = (v: number) => (high > low ? 3 + (1 - (v - low) / (high - low)) * (HEIGHT - 6) : HEIGHT / 2)
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    const wanted = start + ((e.clientX - box.left) / box.width) * (end - start)
    setAt(seconds.reduce((best, t, i) => (Math.abs(t - wanted) < Math.abs(seconds[best]! - wanted) ? i : best), 0))
  }
  const text = (v: number | null | undefined, u: string) => (v === null || v === undefined ? '–' : `${formatValue(v, 5)}${u}`)
  return (
    <div className="curve">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} width={WIDTH} height={HEIGHT} aria-hidden="true" onPointerMove={move} onPointerLeave={() => setAt(null)}>
        <path className="after" d={linePath(after, x, y)} />
        <path className="before" d={linePath(before, x, y)} />
        {at !== null && <line x1={x(at)} x2={x(at)} y1="0" y2={HEIGHT} />}
      </svg>
      <div className="readout">{at === null ? <>{formatValue(start, 5)} s<span>{formatValue(end, 5)} s</span></> : <><i className="before" />{text(before[at], unit[0])}<i className="after" />{text(after[at], unit[1])}<span>{formatValue(seconds[at]!, 5)} s</span></>}</div>
    </div>
  )
}
