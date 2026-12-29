import { useVirtualizer } from '@tanstack/react-virtual'
import { type KeyboardEvent, useEffect, useId, useMemo, useRef, useState } from 'react'
import { Icon } from '../../shared/ui'
import { count } from './code'
import { TreeIcon } from './TreeIcon'
import { above, countIn, type Row, rowsOf } from './folders'
import { openAtFirst, treeOfPaths } from './reading'

const ROW = 28, STEP = 18

/** The files of a version in their folders. `kept`: the folders that were open before */
export function PathTree({ paths, shown, kept, keep, go }: { paths: string[]; shown: string; kept?: ReadonlySet<string>; keep: (open: ReadonlySet<string>) => void; go: (path: string) => void }) {
  const id = useId()
  const box = useRef<HTMLDivElement>(null)
  const root = useMemo(() => treeOfPaths(paths), [paths])
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set([...(kept ?? openAtFirst(root, paths.length)), ...above(shown)]))
  useEffect(() => keep(open), [open])
  // The folder of the file that is open, also when a hit or a link has opened it
  useEffect(() => { if (shown) setOpen((now) => (above(shown).every((x) => now.has(x)) ? now : new Set([...now, ...above(shown)]))) }, [shown])
  const amount = useMemo(() => countIn(root), [root])
  const rows = useMemo(() => rowsOf(root, '', open).slice(1), [root, open]) // without the one for the version itself
  const [active, setActive] = useState(shown)
  const at = Math.max(rows.findIndex((r) => r.path === active), 0)
  const virtual = useVirtualizer({ count: rows.length, getScrollElement: () => box.current, estimateSize: () => ROW, overscan: 12 })
  useEffect(() => {
    if (!shown) return
    setActive(shown)
    const index = rows.findIndex((r) => r.path === shown)
    if (index >= 0) virtual.scrollToIndex(index)
  }, [shown, virtual])

  const move = (index: number) => { const to = Math.min(Math.max(index, 0), rows.length - 1); if (rows[to]) { setActive(rows[to].path); virtual.scrollToIndex(to) } }
  const turn = (row: Row, to = !open.has(row.path)) => { const next = new Set(open); if (to) next.add(row.path); else next.delete(row.path); setOpen(next) }
  const use = (row: Row) => { setActive(row.path); if (row.folder) turn(row); else go(row.path) }
  const press = (e: KeyboardEvent) => {
    const row = rows[at]
    if (!row || e.ctrlKey || e.metaKey || e.altKey) return
    const isOpen = !!row.folder && open.has(row.path)
    if (e.key === 'ArrowDown') move(at + 1)
    else if (e.key === 'ArrowUp') move(at - 1)
    else if (e.key === 'Home') move(0)
    else if (e.key === 'End') move(rows.length - 1)
    else if (e.key === 'ArrowRight') { if (row.folder && !isOpen) turn(row, true); else move(at + 1) }
    else if (e.key === 'ArrowLeft') { if (isOpen) turn(row, false); else { let up = at - 1; while (up > 0 && rows[up]!.depth >= row.depth) up--; move(up) } }
    else if (e.key === 'Enter' || e.key === ' ') use(row)
    else return
    e.preventDefault()
  }
  return (
    <div ref={box} className="code-tree" role="tree" aria-label="Files" tabIndex={0} aria-activedescendant={rows.length ? `${id}-${at}` : undefined} onKeyDown={press}>
      <div role="presentation" style={{ height: virtual.getTotalSize() }}>
        {virtual.getVirtualItems().map(({ index, start }) => {
          const row = rows[index]!, { path, folder } = row, isOpen = !!folder && open.has(path)
          return (
            <div key={path} id={`${id}-${index}`} role="treeitem" aria-level={row.depth} aria-expanded={folder ? isOpen : undefined} aria-selected={path === shown} aria-label={row.name} title={path}
              data-folder={!!folder || undefined} className={`code-row${index === at ? ' active' : ''}${folder ? '' : ' code-path'}`} style={{ transform: `translateY(${start}px)` }} onClick={() => use(row)}>
              <span className="guides" style={{ width: (row.depth - 1) * STEP }} />
              <span className="turn">{folder && <Icon name={isOpen ? 'down' : 'right'} size={14} />}</span>
              <TreeIcon name={row.name} folder={!!folder} open={isOpen} />
              <span className="name">{row.name}</span>
              {folder && !isOpen && <span className="amount">{count(amount.get(path)!, 'file')}</span>}
            </div>
          )
        })}
      </div>
    </div>
  )
}
