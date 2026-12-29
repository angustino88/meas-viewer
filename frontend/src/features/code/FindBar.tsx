import { type KeyboardEvent, type RefObject, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react'
import { formatCount } from '../../shared/format'
import { IconButton } from '../../shared/ui'
import { findIn, hitFrom, lineIn, type Range } from './reading'

interface File { box: RefObject<HTMLElement | null>; lines: string[]; from: () => number; show: (line: number) => void; goTo: (line: number) => void }

/** Find in a file, with Ctrl+F as in the browser, which only knows the lines that are in the page. `from`: where the search begins, `show`: brings a line into view */
export function useFind({ box, lines, from, show, goTo }: File) {
  const place = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [at, setAt] = useState(0)
  const begin = useRef(1)
  const wanted = useDeferredValue(open ? text : '')
  const line = lineIn(wanted, lines.length)
  const hits = useMemo(() => (line === null && !wanted.startsWith(':') ? findIn(lines, wanted) : []), [lines, wanted, line])
  const byLine = useMemo(() => {
    const found = new Map<number, Range[]>()
    hits.forEach((h, i) => { const r = { from: h.from, to: h.to, now: i === at }, all = found.get(h.line); if (all) all.push(r); else found.set(h.line, [r]) })
    return found
  }, [hits, at])
  // From where somebody reads on, also after another file was opened
  useEffect(() => {
    if (!hits.length) return
    const first = hitFrom(hits, begin.current)
    setAt(first)
    show(hits[first]!.line)
  }, [hits])
  const step = (by: number) => {
    if (!hits.length) return
    const next = (at + by + hits.length) % hits.length
    setAt(next)
    begin.current = hits[next]!.line
    show(hits[next]!.line)
  }
  const begins = () => {
    const marked = getSelection()?.toString() ?? '' // as in an editor, what is marked is searched
    if (marked.trim() && !marked.includes('\n') && marked.length < 200 && box.current?.contains(getSelection()!.anchorNode)) setText(marked)
    begin.current = from()
    setOpen(true)
    requestAnimationFrame(() => input.current?.select())
  }
  const close = () => { setOpen(false); box.current?.focus({ preventScroll: true }) }

  const latest = useRef(begins)
  useEffect(() => { latest.current = begins })
  useEffect(() => {
    // Next to the graph, the keys are only for the code after somebody has used it. A click on a button leaves the focus nowhere.
    let used = true
    const around = () => place.current?.closest('dialog, .code-pane')
    const point = (e: PointerEvent) => { used = !!around()?.contains(e.target as Node) }
    const press = (e: globalThis.KeyboardEvent) => {
      if (e.key.toLowerCase() !== 'f' || !(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return
      const over = [...document.querySelectorAll('dialog[open]')].at(-1)
      const mine = around()
      if (!mine || (over && over !== mine) || !(mine.contains(document.activeElement) || (used && document.activeElement === document.body))) return
      e.preventDefault()
      latest.current()
    }
    addEventListener('pointerdown', point, true)
    addEventListener('keydown', press)
    return () => { removeEventListener('pointerdown', point, true); removeEventListener('keydown', press) }
  }, [])

  const keys = (e: KeyboardEvent) => {
    if (e.key === 'Escape') close() // and not the window
    else if (e.key !== 'Enter' || e.target !== input.current) return
    else if (line !== null) { setOpen(false); goTo(line) } else step(e.shiftKey ? -1 : 1)
    e.preventDefault()
    e.stopPropagation()
  }
  const says = line !== null ? `Enter goes to line ${line}` : !wanted || wanted.startsWith(':') ? '' : hits.length ? `${formatCount(at + 1)} of ${formatCount(hits.length)}` : 'Not found'
  return {
    place, open,
    toggle: () => (open ? close() : begins()),
    /** What to mark in a line, or null when nothing is searched */
    ranges: (n: number) => (wanted && open ? byLine.get(n) ?? [] : null),
    bar: { input, text, says, some: hits.length > 0, change: setText, keys, step, close },
  }
}

export const FindBar = ({ input, text, says, some, change, keys, step, close }: ReturnType<typeof useFind>['bar']) => (
  <div className="code-find-bar" role="search" onKeyDown={keys}>
    <input ref={input} autoFocus aria-label="Find in this file" placeholder="Text, or :120 for line 120" maxLength={200} value={text} onChange={(e) => change(e.target.value)} />
    <span className="muted small" role="status">{says}</span>
    <IconButton icon="up" label="The one before (Shift+Enter)" disabled={!some} onClick={() => step(-1)} />
    <IconButton icon="down" label="The next one (Enter)" disabled={!some} onClick={() => step(1)} />
    <IconButton icon="close" label="Close the search (Esc)" onClick={close} />
  </div>
)
