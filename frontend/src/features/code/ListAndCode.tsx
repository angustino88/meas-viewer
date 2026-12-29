import type { CSSProperties, ReactNode } from 'react'
import { PaneBorder } from '../analysis/PaneBorder'
import { usePaneWidth } from '../analysis/widths'

/** A list on the left, and the code on the right. The border between them can be dragged, because the paths of files are long. */
export function ListAndCode({ children }: { children: ReactNode }) {
  const width = usePaneWidth('code-list')
  return (
    <div className="code-browse" style={width === null ? undefined : { '--code-list': `${width}px` } as CSSProperties}>
      {children}
      <PaneBorder pane="code-list" side="left" least={200} gap={12} className="code-border" label="Width of the list" />
    </div>
  )
}
