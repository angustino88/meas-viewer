import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { GraphPoint, GraphSource, GraphTrust } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Notice, Spinner } from '../../shared/ui'
import { openAnswer } from './assistant'
import { placed, shortened, THINGS, TRUST, TRUST_WHY, width } from './connections'
import { count, date, type KnowledgeView } from './KnowledgeDialog'
import './connections.css'

type Go = (view: KnowledgeView) => void
type At = { kind: string; key: string }

const nameOf = (kind: string) => THINGS[kind]?.one ?? kind
const TrustTag = ({ of }: { of: GraphTrust }) => <span className={`tag trust ${of}`} title={TRUST_WHY[of]}>{TRUST[of]}</span>

/** Opens an entry, or the recording with the answer */
const opened = (x: GraphSource, go: Go, close: () => void, recording = '') => () => {
  if (x.origin === 'entry') go({ show: 'entry', id: x.local ? x.id : `hub-${x.id}` })
  else if (x.origin === 'archive') go({ show: 'archived', id: x.id })
  else { close(); openAnswer(x.measurement_id!, x.id, recording) }
}
const factsOf = (x: GraphSource) => [x.origin === 'entry' ? x.kind![0]!.toUpperCase() + x.kind!.slice(1) : x.origin === 'archive' ? 'Answer in the archive' : 'Answer of the assistant', !x.local && 'from another team', date(x.at)].filter(Boolean).join(' · ')

/** What belongs together in all entries and answers. `at`: the point in the middle, or none to choose one */
export function Connections({ space, at, recording, go, close }: { space: string; at: At | null; recording: string; go: Go; close: () => void }) {
  const choose = (x: At | null) => go({ show: 'graph', ...x })
  return (
    <div className="connections">
      <h3>Connections</h3>
      {at ? <Point key={`${at.kind} ${at.key}`} space={space} at={at} recording={recording} choose={choose} go={go} close={close} /> : <Choose space={space} choose={choose} />}
    </div>
  )
}

function Choose({ space, choose }: { space: string; choose: (x: At) => void }) {
  const [text, setText] = useState('')
  const [wanted, setWanted] = useState('')
  const [kind, setKind] = useState<string | null>(null)
  useEffect(() => { const timer = setTimeout(() => setWanted(text.trim()), 250); return () => clearTimeout(timer) }, [text])
  const { data, error } = useQuery({ queryKey: ['knowledge', space, 'graph', wanted, kind], queryFn: () => api.graph(space, wanted, kind), staleTime: 0, placeholderData: keepPreviousData })
  return (
    <>
      <p className="muted small">Meadas reads every entry and every finished answer of the assistant by itself, and connects those that are about the same thing. Choose one to see what belongs to it.</p>
      <input type="search" aria-label="Search the connections" placeholder="A cause, a signal or a trouble code" value={text} onChange={(e) => setText(e.target.value)} />
      <div className="folder-tags" role="group" aria-label="Kind">
        {Object.entries(THINGS).map(([k, { many }]) => <button key={k} type="button" className="tag" aria-pressed={kind === k} onClick={() => setKind(kind === k ? null : k)}>{many}</button>)}
      </div>
      {error && <Notice tone="error">{error.message}</Notice>}
      {!data && !error && <Spinner label="Loading" />}
      {data && (data.things.length ? (
        <ul className="knowledge-list">
          {data.things.map((x) => (
            <li key={`${x.kind} ${x.key}`}>
              <button type="button" className="entry" onClick={() => choose(x)}><b>{x.name}</b> <span className="muted small">{nameOf(x.kind)} · in {formatCount(x.count)}</span>{x.trust && x.kind === 'cause' && <TrustTag of={x.trust} />}</button>
            </li>
          ))}
        </ul>
      ) : <p className="empty">{wanted || kind ? 'Nothing fits to this.' : 'Nothing is connected yet. Ask the assistant something, or write down a case.'}</p>)}
      {data && <p className="muted small">Read so far: {count(data.entries, 'entry', 'entries')} and {count(data.sessions, 'answer')} of this workspace. New ones follow within a few minutes.</p>}
    </>
  )
}

function Point({ space, at, recording, choose, go, close }: { space: string; at: At; recording: string; choose: (x: At | null) => void; go: Go; close: () => void }) {
  const { data: x, error } = useQuery({ queryKey: ['knowledge', space, 'graph-point', at.kind, at.key], queryFn: () => api.graphPoint(space, at.kind, at.key), staleTime: 0, retry: false })
  return (
    <>
      <p><button type="button" className="link small" onClick={() => choose(null)}>Choose something else</button></p>
      {error && <Notice tone="error">{error.message}</Notice>}
      {!x && !error && <Spinner label="Loading" />}
      {x && (
        <>
          <Picture of={x} choose={choose} />
          {x.similar.length > 0 && <p className="small">Similar causes in other words: {x.similar.map((y, i) => <span key={y.key}>{i > 0 && ', '}<button type="button" className="link" onClick={() => choose(y)}>{y.name}</button> ({formatCount(y.count)})</span>)}</p>}
          <h4>Who says it</h4>
          <ul className="knowledge-list">
            {x.sources.map((y) => <li key={y.id}><button type="button" className="entry" onClick={opened(y, go, close, recording)}><b>{y.title}</b> <span className="muted small">{factsOf(y)}</span><TrustTag of={y.trust} />{y.contradicted && <span className="tag trust ruled_out" title="Another entry says something else, and nobody has settled it. See Contradictions">Contradicted</span>}</button></li>)}
          </ul>
          {x.total > x.sources.length && <p className="muted small">The first {x.sources.length} of {formatCount(x.total)}.</p>}
        </>
      )}
    </>
  )
}

const WIDE = 800, SIDE = 250, MIDDLE = 180
/** The point in the middle with its lines. A click on another one puts that in the middle. */
function Picture({ of, choose }: { of: GraphPoint; choose: (x: At) => void }) {
  const { points, height, hidden } = placed(of.links)
  if (!points.length) return <p className="empty"><b>{of.name}</b> is not connected with anything else yet.</p>
  const left = (WIDE - MIDDLE) / 2, right = left + MIDDLE, centre = height / 2
  const trusts = (Object.keys(TRUST) as GraphTrust[]).filter((t) => points.some((x) => x.trust === t))
  return (
    <figure className="knowledge-graph">
      <div style={{ height }}>
        <svg viewBox={`0 0 ${WIDE} ${height}`} preserveAspectRatio="none" aria-hidden="true">
          {points.map((x) => {
            const [from, to] = x.side === 'left' ? [SIDE, left] : [WIDE - SIDE, right], half = (from + to) / 2
            return <path key={`${x.kind} ${x.key}`} className={x.trust} strokeWidth={width(x, of.links)} d={`M${from} ${x.y}C${half} ${x.y} ${half} ${centre} ${to} ${centre}`} />
          })}
        </svg>
        <strong style={{ top: centre }} title={of.name}><small>{nameOf(of.kind)}</small>{shortened(of.name, 60)}</strong>
        {points.map((x) => (
          <button key={`${x.kind} ${x.key}`} type="button" className={`${x.side} ${x.trust}`} style={{ top: x.y }} title={`${shortened(of.name, 60)} ${x.relation} ${x.name}\n${TRUST_WHY[x.trust]}`}
            aria-label={`${x.relation} ${nameOf(x.kind)} ${x.name}, ${TRUST[x.trust].toLowerCase()}, in ${count(x.count, 'entry or answer', 'entries and answers')}`} onClick={() => choose(x)}>
            <small>{x.relation} · {nameOf(x.kind)} · {formatCount(x.count)}</small><span>{x.name}</span>
          </button>
        ))}
      </div>
      <figcaption className="muted small">
        {trusts.map((t) => <span key={t} title={TRUST_WHY[t]}><i className={t} />{TRUST[t]}</span>)}
        <span>Thicker lines are seen more often, and in fewer other places.{hidden > 0 && (hidden === 1 ? ' One weaker one is not shown.' : ` ${formatCount(hidden)} weaker ones are not shown.`)}</span>
      </figcaption>
    </figure>
  )
}

/** Below an entry: others about the same things, and which things these are */
export function Related({ space, source, go, close }: { space: string; source: string; go: Go; close: () => void }) {
  const { data } = useQuery({ queryKey: ['knowledge', space, 'related', source], queryFn: () => api.graphRelated(space, source), staleTime: 0 })
  if (!data?.length) return null
  return (
    <section className="related">
      <h4 className="muted small">Connected with</h4>
      <ul>
        {data.map((x) => (
          <li key={x.id}>
            <button type="button" className="link" onClick={opened(x, go, close)}>{x.title}</button> <span className="muted small">{factsOf(x)}, by {x.via.map((y, i) => <span key={`${y.kind} ${y.key}`}>{i > 0 && ', '}<button type="button" className="link small" onClick={() => go({ show: 'graph', kind: y.kind, key: y.key })}>{y.name}</button></span>)}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
