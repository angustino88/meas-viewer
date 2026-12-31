import { type PointerEvent, useMemo, useState } from 'react'
import { formatSeconds } from '../../shared/format'
import { type Finding, KINDS, markAt, marksOf } from './bus'
import { useSize } from './range'

const HEIGHT = 20

/** Where in the recording the findings are. A click goes to the closest one. The list below says the same for a keyboard. */
export function FindingsStrip({ rows, picked, duration, pick }: { rows: Finding[]; picked: Finding | null; duration: number; pick: (finding: Finding) => void }) {
  const [box, { width }] = useSize<HTMLDivElement>()
  const [at, setAt] = useState<number | null>(null)
  const marks = useMemo(() => marksOf(rows, duration), [rows, duration])
  const find = (e: PointerEvent | React.MouseEvent) => markAt(marks, (e.clientX - box.current!.getBoundingClientRect().left) / width, 12 / width)
  const here = at === null ? null : marks[at]
  const shape = ({ from, to }: { from: number; to: number }) => ({ x: Math.min(from * width, width - 2), width: Math.max((to - from) * width, 2) })
  const chosen = marks.find((m) => m.finding === picked)
  return (
    <div className="findings-strip">
      <span className="muted small">0 s</span>
      <div ref={box} className={here ? 'near' : ''} onPointerMove={(e) => setAt(find(e))} onPointerLeave={() => setAt(null)} onClick={(e) => { const i = find(e); if (i !== null) pick(marks[i]!.finding) }}>
        <svg width={width} height={HEIGHT} role="img" aria-label="Where in the recording the findings are">
          {marks.map((m, i) => <rect key={i} className={m.to - m.from > 0.02 ? 'long' : ''} {...shape(m)} y={3} height={HEIGHT - 6} />)}
          {[chosen, here].map((m, i) => m && <rect key={`on${i}`} className="on" {...shape(m)} y={0} height={HEIGHT} />)}
        </svg>
        {here && <p className={here.from > 0.5 ? 'before' : ''} style={{ left: `${here.from * 100}%` }}><b>{formatSeconds(here.finding.start_ns, 3)} s</b> {KINDS[here.finding.kind]}: {here.finding.id && `${here.finding.name}, `}{here.finding.text}</p>}
      </div>
      <span className="muted small">{formatSeconds(duration, 1)} s</span>
    </div>
  )
}
