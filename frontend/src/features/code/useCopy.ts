import { type KeyboardEvent, type RefObject, useCallback, useEffect, useState } from 'react'
import { flushSync } from 'react-dom'
import { defaultRangeExtractor, type Range as Lines } from '@tanstack/react-virtual'
import { between, type Spot } from './reading'

const rowOf = (node: Node | null) => (node instanceof Element ? node : node?.parentElement)?.closest<HTMLElement>('[data-row]') ?? null

/** The place of one end of the selection in the text. What is before the code in a row (`data-aside`) is no part of it. */
function spotOf(box: HTMLElement, node: Node, offset: number, lines: string[]): Spot | null {
  const row = rowOf(node)
  if (!row || !box.contains(row)) return null
  const range = document.createRange()
  range.setStart(row, 0)
  range.setEnd(node, offset)
  const aside = [...row.querySelectorAll<HTMLElement>(':scope > [data-aside]')].reduce((sum, x) => sum + x.textContent.length, 0)
  const line = Number(row.dataset.row)
  return { line, column: Math.min(Math.max(range.toString().length - aside, 0), lines[line - 1]?.length ?? 0) }
}

/**
 * Copies code with its line breaks, and also the lines that are not in the page. The rows where the selection begins and
 * ends stay in the page while somebody scrolls, otherwise the browser would lose these places.
 */
export function useCopy(box: RefObject<HTMLElement | null>, lines: string[]) {
  const [ends, setEnds] = useState<number[]>([])
  useEffect(() => {
    const changed = () => {
      const s = getSelection()
      const rows = s && !s.isCollapsed ? [s.anchorNode, s.focusNode].map(rowOf).filter((r) => r && box.current?.contains(r)).map((r) => Number(r!.dataset.row)) : []
      const now = [...new Set(rows)].sort((a, b) => a - b)
      setEnds((old) => (old.join() === now.join() ? old : now))
    }
    const copy = (e: ClipboardEvent) => {
      const s = getSelection()
      if (!s?.rangeCount || s.isCollapsed || !box.current || !e.clipboardData) return
      if ((e.target as Element).closest?.('input, textarea')) return // it has a selection of its own
      const range = s.getRangeAt(0)
      if (!range.intersectsNode(box.current)) return
      const from = spotOf(box.current, range.startContainer, range.startOffset, lines), to = spotOf(box.current, range.endContainer, range.endOffset, lines)
      if (!from && !to) return
      e.clipboardData.setData('text/plain', between(lines, from ?? { line: 1, column: 0 }, to ?? { line: lines.length, column: lines.at(-1)?.length ?? 0 }))
      e.preventDefault()
    }
    document.addEventListener('selectionchange', changed)
    document.addEventListener('copy', copy)
    return () => { document.removeEventListener('selectionchange', changed); document.removeEventListener('copy', copy) }
  }, [box, lines])
  const rangeExtractor = useCallback((range: Lines) => [...new Set([...defaultRangeExtractor(range), ...ends.map((x) => x - 1).filter((x) => x < range.count)])].sort((a, b) => a - b), [ends])
  /** Ctrl+A: the whole file, and nothing around it */
  const selectAll = (e: KeyboardEvent) => {
    if (e.key.toLowerCase() !== 'a' || !(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || !lines.length) return
    e.preventDefault()
    e.stopPropagation()
    flushSync(() => setEnds(lines.length > 1 ? [1, lines.length] : [1]))
    const row = (n: number) => box.current!.querySelector(`[data-row="${n}"]`)
    const [first, last] = [row(1), row(lines.length)]
    if (first && last) getSelection()?.setBaseAndExtent(first, 0, last, last.childNodes.length)
  }
  return { rangeExtractor, selectAll }
}
