import { create } from 'zustand'
import { watchWindow } from '../../shared/windows'
import { useLayout } from '../workspace/shortcuts'
import { NO_FILTER, useTrace, useTracePlace } from './state'

/** The trace in a window of its own, next to the other panels. It is still a part of this page, so the probes, filters and columns are the same. */
export const useTraceWindow = create<{ win: Window | null; ready: boolean }>()(() => ({ win: null, ready: false })) // ready: it has its styles

/** Moving the trace builds it again. It goes to the rows where it was. */
const keepRows = () => useTracePlace.setState((s) => ({ wanted: s.place }))

const SMALLEST = 640

/** Only after a click: browsers block other windows. Returns whether there is one. */
export function openTraceWindow(): boolean {
  const { win: open } = useTraceWindow.getState()
  if (open) { open.focus(); return true }
  const width = Math.max(Math.round(screen.availWidth / 2), SMALLEST), height = Math.round(screen.availHeight * 0.8)
  const left = ((screen as { availLeft?: number }).availLeft ?? 0) + screen.availWidth - width
  const win = window.open('/window.html', '', `popup,width=${width},height=${height},left=${left},top=${Math.round(screen.availHeight * 0.1)}`)
  if (!win) {
    useLayout.setState({ notice: 'The browser has blocked the window of the trace. Allow pop-ups for this page, and try again.' })
    return false
  }
  keepRows()
  useTraceWindow.setState({ win, ready: false })
  addEventListener('pagehide', closeTraceWindow, { once: true }) // without this page it would be empty
  void fill(win)
  return true
}

const isOpen = (win: Window) => useTraceWindow.getState().win === win

/** Waits for the empty page, and gives it the styles of this one. */
async function fill(win: Window) {
  while (!win.closed && (win.location.pathname !== '/window.html' || win.document.readyState !== 'complete')) await new Promise((done) => setTimeout(done, 20))
  if (win.closed) return isOpen(win) && closeTraceWindow()
  watchWindow(win)
  win.addEventListener('pagehide', () => { if (isOpen(win)) closeTraceWindow() })
  const to = win.document
  to.documentElement.dataset.theme = document.documentElement.dataset.theme
  await Promise.all([...document.querySelectorAll('style, link[rel=stylesheet]')].map((from) => {
    const copy = to.importNode(from, true)
    const loaded = copy.localName === 'link' && new Promise((done) => { copy.addEventListener('load', done); copy.addEventListener('error', done) })
    to.head.append(copy)
    return loaded
  }))
  if (isOpen(win)) useTraceWindow.setState({ ready: true })
}

export function closeTraceWindow() {
  const { win } = useTraceWindow.getState()
  if (!win) return
  keepRows()
  useTraceWindow.setState({ win: null, ready: false })
  win.close()
}

type Messages = string[] | null // null: all
const only = (messages: Messages) => ({ ...NO_FILTER, messages: messages && { hide: false, keys: messages } })
let last: string | null = null // the filter with which another panel has opened the trace

/** From another panel: only these messages, at this time. In the window of the trace when it is open, or when it is wanted. */
export function showInTrace(messages: Messages, t_ns: number, inWindow = false) {
  if (inWindow) openTraceWindow()
  const { win } = useTraceWindow.getState()
  last = JSON.stringify(only(messages))
  useTracePlace.setState({ wanted: null })
  useLayout.setState({ tracing: { messages, t_ns }, ...(!win && { bottom: 'trace' }) })
  win?.focus()
}

/** Ctrl+click, or Cmd+click on a Mac, opens another window, as with links. */
export const wantsWindow = (e: { ctrlKey: boolean; metaKey: boolean }) => e.ctrlKey || e.metaKey

/**
 * A row was chosen in another panel, next to the window of the trace. The link to the probe brings the trace to its time. Its messages
 * are shown too, but only as long as the filter is still the one that such a row has set.
 */
export function followInTrace(messages: Messages, t_ns: number) {
  const { filter, follow, fixed } = useTrace.getState()
  if (!useTraceWindow.getState().win || !follow || fixed || JSON.stringify(filter) !== last) return
  const wanted = JSON.stringify(only(messages))
  if (wanted === last) return
  last = wanted
  useLayout.setState({ tracing: { messages, t_ns } })
}
