import { useState } from 'react'
import { IconButton, Notice } from '../../shared/ui'
import { date } from './attempts'
import { ABOUT, type About, type Experience as Of, kept, type Point, saidBy } from './experience'

/** What several cases about the same problem teach together. The AI has written it, and it counts only
 *  after an expert has read it: that is the form here. `confirm` and `remove`: null for everybody else */
export function Experience({ of: x, titles, busy, confirm: save, remove }: { of: Of; titles: ReadonlyMap<string, string>; busy: boolean; confirm: ((title: string, points: Point[]) => void) | null; remove: (() => void) | null }) {
  const [title, setTitle] = useState(x.title)
  const [points, setPoints] = useState(x.points)
  const checking = !!save && !x.checked && !x.again
  const has = (k: About) => (checking ? points : x.points).some((y) => y.about === k)
  return (
    <section className={`experience ${x.checked && !x.again ? 'checked' : ''}`} aria-label={`Experience: ${x.title}`}>
      <p className="small"><b>Experience from {x.points.length ? new Set(x.points.flatMap((y) => y.cases)).size : 0} cases</b> <span className="muted">· {x.checked ? `checked by an expert, ${date(x.at)}` : 'proposed by the AI, nobody has checked it'}{x.more > 0 && ` · ${x.more === 1 ? '1 case is' : `${x.more} cases are`} not in it yet`}</span></p>
      {x.again && <Notice tone="warning">One of its cases has changed. Only experts and administrators see this experience now. Let the AI propose it again.</Notice>}
      {checking ? <input aria-label="Title of the experience" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} /> : <h5>{x.title}</h5>}
      {(Object.keys(ABOUT) as About[]).filter(has).map((k) => (
        <div key={k}>
          <span className="muted small">{ABOUT[k]}</span>
          <ul>{(checking ? points : x.points).map((y, n) => y.about === k && (
            <li key={n}>
              {checking ? <span className="experience-point">
                <textarea aria-label={`${ABOUT[k]}: ${y.text}`} rows={2} maxLength={600} value={y.text} onChange={(e) => setPoints(points.map((z, m) => (m === n ? { ...z, text: e.target.value } : z)))} />
                <IconButton icon="close" label="Take this point out" onClick={() => setPoints(points.filter((_, m) => m !== n))} />
              </span> : y.text}
              <div className="muted small">From {saidBy(y, titles)}</div>
            </li>
          ))}</ul>
        </div>
      ))}
      {(checking || remove) && <p className="experience-act">
        {checking && <button type="button" className="primary" disabled={busy || !title.trim() || !kept(points).length} onClick={() => save(title, kept(points))}>It is right</button>}
        {remove && <button type="button" disabled={busy} onClick={remove}>Delete the experience</button>}
        {checking && <span className="muted small">Compare it with the cases first. Correct what is wrong, or take it out. Then everybody who can open all of these cases sees it, and the assistant uses it.</span>}
      </p>}
    </section>
  )
}
