import { useId, useRef, useState } from 'react'
import { type SearchMode, setSearchOptions, useSearchOptions } from './search'

const MODES: Record<SearchMode, { sign: string; label: string; example: string }> = {
  words: { sign: 'Ab', label: 'Words', example: 'speed eng, in any order. *Dem* works too' },
  wildcards: { sign: '*?', label: 'Wildcards', example: 'Eng* starts, *Speed ends, ? is one character' },
  regex: { sign: '.*', label: 'Regular expression', example: '^Engine.*(Speed|Torque)$' },
}
const WIDTH = 330

/** The button next to a search, with how it searches. Shown above everything, because the signal list and dialogs would cut it off. */
export function SearchMenu() {
  const options = useSearchOptions()
  const [open, setOpen] = useState(false)
  const id = useId()
  const menu = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const { sign, label } = MODES[options.mode]
  const title = `Search options: ${[label, options.matchCase && 'match case', options.comments && 'also in comments'].filter(Boolean).join(', ')}`

  function place() {
    const box = button.current!.getBoundingClientRect()
    Object.assign(menu.current!.style, { left: `${Math.max(Math.min(box.left, innerWidth - WIDTH - 8), 8)}px`, top: `${box.bottom + 4}px` })
  }
  return (
    <>
      <button ref={button} type="button" className={`icon-button search-mode ${options.mode !== 'words' || options.matchCase || options.comments ? 'on' : ''}`}
        popoverTarget={id} aria-expanded={open} aria-label={title} title={title} onMouseDown={(e) => e.preventDefault() /* the search keeps the focus */}>
        {sign}
      </button>
      <div ref={menu} id={id} popover="auto" className="search-menu" role="group" aria-label="Search options" style={{ width: WIDTH }}
        onBeforeToggle={(e) => { if (e.newState === 'open') place() }}
        onToggle={(e) => { setOpen(e.newState === 'open'); if (e.newState === 'open') menu.current!.querySelector<HTMLElement>('input:checked')?.focus() }}
        onKeyDown={(e) => { if (e.key === 'Escape') e.stopPropagation() /* only closes this menu */ }}>
        {Object.entries(MODES).map(([mode, { label, example }]) => (
          <label key={mode}>
            <input type="radio" name={id} checked={options.mode === mode} onChange={() => setSearchOptions({ mode: mode as SearchMode })} />
            <span>{label}<small>{example}</small></span>
          </label>
        ))}
        <hr />
        <label><input type="checkbox" checked={options.matchCase} onChange={(e) => setSearchOptions({ matchCase: e.target.checked })} /><span>Match case</span></label>
        <label><input type="checkbox" checked={options.comments} onChange={(e) => setSearchOptions({ comments: e.target.checked })} /><span>Search in comments</span></label>
      </div>
    </>
  )
}
