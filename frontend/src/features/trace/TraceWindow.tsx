import { type ReactNode, useEffect, useMemo } from 'react'
import { createPortal } from 'react-dom'
import { useTheme } from '../../shared/theme'
import { titleOf } from '../../shared/title'
import { IconButton } from '../../shared/ui'
import { usedWindow } from '../../shared/windows'
import { useLayout } from '../workspace/shortcuts'
import { closeTraceWindow, openTraceWindow, useTraceWindow } from './window'

/** What is in the window of the trace, while it is open. */
export function TraceWindow({ title, children }: { title: string; children: ReactNode }) {
  const { win, ready } = useTraceWindow()
  const theme = useTheme((s) => s.theme)
  useEffect(() => { if (win && ready) win.document.documentElement.dataset.theme = theme }, [win, ready, theme])
  useEffect(() => { if (win && ready) win.document.title = titleOf(title) }, [win, ready, title])
  return win && ready && createPortal(<div className="own-window">{children}</div>, win.document.body)
}

/** A dialog that is opened from the trace appears in the window in which the user is. `of`: not empty while it is open. */
export function WhereUsed({ of, children }: { of: unknown; children: ReactNode }) {
  const win = useTraceWindow((s) => s.win)
  const there = useMemo(() => !!of && !!win && usedWindow() === win, [of, win])
  return there ? createPortal(children, win!.document.body) : children
}

/** In the panel, instead of the trace. */
export const TraceIsAway = () => (
  <div className="empty trace-away">
    <p>The trace is in its own window.</p>
    <button type="button" onClick={openTraceWindow}>Show the window</button> <button type="button" onClick={closeTraceWindow}>Return it to this window</button>
  </div>
)

/** Next to the tabs, while the trace is open there. */
export function OutButton() {
  const away = useTraceWindow((s) => !!s.win)
  return !away && <IconButton icon="outside" label="Open the trace in its own window" onClick={openTraceWindow} />
}

/** In the window. */
export function BackButton() {
  const away = useTraceWindow((s) => !!s.win)
  return away && <IconButton icon="inside" label="Return the trace to the main window" onClick={() => { useLayout.setState({ bottom: 'trace' }); closeTraceWindow() }} />
}

/** Next to “Trace” in another panel. When the window is open, “Trace” goes there by itself. */
export function InWindowButton({ show }: { show: () => void }) {
  const away = useTraceWindow((s) => !!s.win)
  return !away && <IconButton icon="outside" label="Show it in the trace, in its own window" onClick={show} />
}
