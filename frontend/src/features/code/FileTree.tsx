import { useVirtualizer } from '@tanstack/react-virtual'
import { type KeyboardEvent, useEffect, useId, useMemo, useRef, useState } from 'react'
import { formatCount } from '../../shared/format'
import { Icon, IconButton } from '../../shared/ui'
import { count } from './code'
import { TreeIcon } from './TreeIcon'
import { above, countIn, filesIn, type Folder, type Paths, type Row, rowsOf } from './folders'
import { fitting, isImported, patternFor, type Rules } from './patterns'

const ROW = 28, STEP = 18

interface Props {
  root: Folder
  name: string
  start: string // the folder that is open at first
  ticked: Paths
  tick: (to: Paths) => void
  rules: Rules
  exclude: (pattern: string, on: boolean) => void
}

/** The folders and files of a repository, to tick what is imported. What the rules leave out stays visible, with the reason. */
export function FileTree({ root, name, start, ticked, tick, rules, exclude }: Props) {
  const id = useId()
  const box = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState<Paths>(() => new Set(['', start, ...above(start)]))
  const [text, setText] = useState('')
  const [only, setOnly] = useState(false)
  const [active, setActive] = useState(start)
  const all = useMemo(() => countIn(root), [root])
  const can = useMemo(() => countIn(root, (f) => isImported(rules, f)), [root, rules])
  const now = useMemo(() => countIn(root, (f) => ticked.has(f) && isImported(rules, f)), [root, rules, ticked])
  const rows = useMemo(() => rowsOf(root, name, open, text, only ? (f) => ticked.has(f) && isImported(rules, f) : undefined), [root, name, open, text, only, ticked, rules])
  const virtual = useVirtualizer({ count: rows.length, getScrollElement: () => box.current, estimateSize: () => ROW, overscan: 12 })
  const at = Math.max(rows.findIndex((r) => r.path === active), 0)

  // Without the search, the folder that was found is somewhere else in the list.
  const [reveal, setReveal] = useState('')
  useEffect(() => { if (reveal && !text) { virtual.scrollToIndex(Math.max(rows.findIndex((r) => r.path === reveal), 0), { align: 'center' }); setReveal('') } }, [reveal, text, rows, virtual])

  const go = (index: number) => { const row = rows[Math.min(Math.max(index, 0), rows.length - 1)]; if (row) { setActive(row.path); virtual.scrollToIndex(rows.indexOf(row)) } }
  const turn = (row: Row, to = !open.has(row.path)) => {
    if (!row.folder) return
    const next = new Set(open)
    // What was found is shown in its place, with all that is around it.
    if (text) { for (const p of [row.path, ...above(row.path)]) next.add(p); setText(''); setReveal(row.path) } else if (to) next.add(row.path); else next.delete(row.path)
    setActive(row.path)
    setOpen(next)
  }
  const stateOf = ({ path, folder }: Row) => {
    const total = folder ? can.get(path)! : Number(isImported(rules, path)), some = folder ? now.get(path)! : Number(total > 0 && ticked.has(path))
    return { total, some, checked: total > 0 && some === total, partly: some > 0 && some < total }
  }
  const toggle = (row: Row) => {
    const { total, checked } = stateOf(row)
    if (!total) return
    const next = new Set(ticked)
    for (const f of row.folder ? filesIn(row.folder) : [row.path]) if (checked) next.delete(f); else next.add(f)
    tick(next)
  }
  const press = (e: KeyboardEvent) => {
    const row = rows[at]
    if (!row || e.target !== e.currentTarget || e.ctrlKey || e.metaKey || e.altKey) return
    const isOpen = !!row.folder && open.has(row.path) && !text
    if (e.key === 'ArrowDown') go(at + 1)
    else if (e.key === 'ArrowUp') go(at - 1)
    else if (e.key === 'Home') go(0)
    else if (e.key === 'End') go(rows.length - 1)
    else if (e.key === 'ArrowRight') { if (row.folder && !isOpen) turn(row, true); else go(at + 1) }
    else if (e.key === 'ArrowLeft') { if (isOpen) turn(row, false); else { let up = at - 1; while (up > 0 && rows[up]!.depth >= row.depth) up--; go(up) } }
    else if (e.key === ' ') toggle(row)
    else if (e.key === 'Enter') { if (row.folder) turn(row); else toggle(row) }
    else if (e.key === 'Delete' && row.path) { const p = patternFor(row.path); exclude(p, !rules.exclude.includes(p)) }
    else return
    e.preventDefault()
  }

  return (
    <div className="code-tree-side">
      <div className="code-tree-tools">
        <input type="search" autoFocus aria-label="Find a file or folder" placeholder="Find a file or folder" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') e.preventDefault() }} />
        <div className="segmented" role="group" aria-label="What the tree shows">
          <button type="button" aria-pressed={!only} onClick={() => setOnly(false)}>All</button>
          <button type="button" aria-pressed={only} onClick={() => setOnly(true)}>To import</button>
        </div>
        <IconButton icon="openAll" label="Open all folders" disabled={!!text} onClick={() => setOpen(new Set(all.keys()))} />
        <IconButton icon="closeAll" label="Close all folders" disabled={!!text} onClick={() => { setOpen(new Set([''])); setActive('') }} />
      </div>
      <div ref={box} className="code-tree" role="tree" aria-label="Files of the repository" aria-multiselectable tabIndex={0} aria-activedescendant={rows.length ? `${id}-${at}` : undefined} onKeyDown={press}>
        <div role="presentation" style={{ height: virtual.getTotalSize() }}>
          {virtual.getVirtualItems().map(({ index, start: y }) => {
            const row = rows[index]!, { path, folder, depth } = row
            const { total, some, checked, partly } = stateOf(row)
            const rule = path ? fitting(rules.exclude, path) : undefined, own = patternFor(path)
            const isOpen = !!folder && (open.has(path) || !!text)
            const module = folder?.module, empty = !!folder && !all.get(path) // only a submodule, and what is around it
            const inside = !!folder && folder.folders.length + folder.files.length > 0
            return (
              <div key={path} id={`${id}-${index}`} role="treeitem" aria-level={depth + 1} aria-expanded={inside ? isOpen : undefined} aria-checked={partly ? 'mixed' : checked} aria-label={row.name} aria-disabled={!total}
                data-folder={!!folder || undefined} className={`code-row${total ? '' : empty ? ' empty' : ' left-out'}${index === at ? ' active' : ''}`} style={{ transform: `translateY(${y}px)` }} title={path || name} onClick={() => { setActive(path); if (folder) turn(row); else toggle(row) }}>
                <span className="guides" style={{ width: depth * STEP }} />
                <span className="turn">{inside && <Icon name={isOpen ? 'down' : 'right'} size={14} />}</span>
                <input type="checkbox" tabIndex={-1} aria-label={`Import ${row.name}`} disabled={!total} checked={checked} ref={(x) => { if (x) x.indeterminate = partly }} onClick={(e) => { e.stopPropagation(); setActive(path) }} onChange={() => toggle(row)} />
                <TreeIcon name={row.name} folder={!!folder} open={isOpen} />
                <span className="name"><Marked name={row.name} text={text} /></span>
                {module && <span className="tag" title={`A repository of its own${module.address && `: ${module.address}`}\nCommit ${module.commit}`}>submodule @ {module.commit.slice(0, 8)}</span>}
                <span className="row-actions" onClick={(e) => e.stopPropagation()}>
                  {folder && path && total > 0 && <button type="button" tabIndex={-1} title="Tick this folder, and nothing else" onClick={() => tick(new Set(filesIn(folder)))}>Only this</button>}
                  {path && !empty && (rules.exclude.includes(own) ? <button type="button" tabIndex={-1} title="Take it out of the list “Exclude”" onClick={() => exclude(own, false)}>Include</button>
                    : !rule && <button type="button" tabIndex={-1} title="Leave it out (Delete key)" onClick={() => exclude(own, true)}>Exclude</button>)}
                </span>
                {empty ? module && <span className={`tag${module.why ? ' unread' : ''}`} title={module.why || 'There is nothing in it that can be imported'}>{module.why ? 'Cannot be read' : 'No source files'}</span>
                  : rule ? <span className="tag" title={`The rule ${rule} leaves it out`}>Excluded{rule !== own && <> by {rule}</>}</span>
                  : !total ? <span className="tag" title={folder ? 'The rules leave out all files in it' : 'It does not fit to “Include only”'}>{folder ? 'Nothing left' : 'Not included'}</span>
                    : folder && <span className={`amount${some ? ' some' : ''}`}>{partly ? `${formatCount(some)} of ${count(total, 'file')}` : count(total, 'file')}</span>}
              </div>
            )
          })}
        </div>
        {!rows.length && <p className="muted small">{only && !now.get('') ? 'Nothing is ticked yet.' : 'No file or folder has this in its name.'}</p>}
      </div>
    </div>
  )
}

function Marked({ name, text }: { name: string; text: string }) {
  const find = text.trim(), at = find ? name.toLowerCase().indexOf(find.toLowerCase()) : -1
  return at < 0 ? name : <>{name.slice(0, at)}<mark>{name.slice(at, at + find.length)}</mark>{name.slice(at + find.length)}</>
}
