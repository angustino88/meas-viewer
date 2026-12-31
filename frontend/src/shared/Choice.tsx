import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef, useState } from 'react'
import { groupsIn, type Option, optionsWith } from './options'
import { Icon, type IconName } from './ui'

const WIDTH = 340 // px at least, so that the texts below the names can be read
const BOTH = 700 // px, for the list with the details beside it
const MANY = 7 // With more, a search is above them

interface Props {
  label: string // for screen readers: what is chosen here
  title?: string
  options: Option[]
  chosen?: string // the ID of an option
  now?: { title: string; about?: string } // what the field says. Without it, the `empty` text
  empty?: string
  icon?: IconName
  adds?: boolean // It adds one more each time, so it looks like a button and not like a field.
  disabled?: boolean
  actions?: { label: string; icon: IconName; onClick: () => void }[] // below the list
  details?: (id: string) => ReactNode // all about the option under the pointer, beside the list. In a narrow window, the texts below the names have to do
  onPick: (id: string) => void
}

/** A field that shows what is chosen, and opens a list with headings, a text for each option and a search. Above everything, because a panel would cut the list off. */
export function Choice({ label, title, options, chosen, now, empty = '', icon, adds = false, disabled, actions = [], details, onPick }: Props) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const [both, setBoth] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const box = useRef<HTMLDivElement>(null)

  function place() {
    const at = button.current!.getBoundingClientRect()
    const wide = !!details && innerWidth >= BOTH + 16
    setBoth(wide)
    const width = Math.min(Math.max(at.width, wide ? BOTH : WIDTH), innerWidth - 16)
    const under = innerHeight - at.bottom - 12, over = at.top - 12
    const below = under >= Math.min(320, over) // the panel is at the bottom of the window, so there is often only room above
    const height = `${Math.min(below ? under : over, 420)}px`
    Object.assign(box.current!.style, {
      width: `${width}px`, maxHeight: height, height: wide ? height : 'auto', // the same for each option, so that nothing jumps
      left: `${Math.max(Math.min(at.left, innerWidth - width - 8), 8)}px`,
      top: below ? `${at.bottom + 4}px` : 'auto', bottom: below ? 'auto' : `${innerHeight - at.top + 4}px`,
    })
  }
  const close = () => box.current?.hidePopover()
  const back = () => { close(); button.current?.focus() } // for the keyboard
  return (
    <div className={`choice ${adds ? 'adds' : ''}`}>
      <button ref={button} type="button" popoverTarget={id} aria-haspopup="listbox" aria-expanded={open} aria-label={[label, now?.title ?? (adds ? '' : empty), now?.about].filter(Boolean).join(' ')} title={title} disabled={disabled}
        onKeyDown={(e) => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (!open) box.current!.showPopover() } }}>
        {icon && <Icon name={icon} />}
        <span className="choice-now">{now ? <><b>{now.title}</b>{now.about && <span className="muted">{now.about}</span>}</> : <span className={adds ? '' : 'muted'}>{empty}</span>}</span>
        {!adds && <Icon name="down" size={14} />}
      </button>
      <div ref={box} id={id} popover="auto" className="choice-list" onBeforeToggle={(e) => { if (e.newState === 'open') place() }} onToggle={(e) => setOpen(e.newState === 'open')}
        onKeyDown={(e) => {
          e.stopPropagation() // Escape only closes this list, and letters are no shortcuts here
          if (e.key === 'Escape') { e.preventDefault(); back() }
        }}
        onBlur={(e) => { if (e.relatedTarget && e.relatedTarget !== button.current && !e.currentTarget.contains(e.relatedTarget)) close() } /* a click on the button closes it by itself */}>
        {open && (
          <>
            <Options label={label} options={options} chosen={chosen} details={both ? details : undefined} onPick={(x) => { back(); onPick(x) }} />
            {actions.length > 0 && <div className="choice-actions">{actions.map((x) => <button key={x.label} type="button" onClick={() => { close(); x.onClick() }}><Icon name={x.icon} /> {x.label}</button>)}</div>}
          </>
        )}
      </div>
    </div>
  )
}

function Options({ label, options, chosen, details, onPick }: Pick<Props, 'label' | 'options' | 'chosen' | 'details' | 'onPick'>) {
  const id = useId()
  const [text, setText] = useState('')
  const [at, setAt] = useState(Math.max(options.findIndex((x) => x.id === chosen), 0))
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const found = optionsWith(options, text)
  const searches = options.length > MANY
  useEffect(() => { (input.current ?? list.current)?.focus({ preventScroll: true }) }, [])
  useEffect(() => { document.getElementById(`${id}-${at}`)?.scrollIntoView({ block: 'nearest' }) }, [id, at])
  function onKey(e: KeyboardEvent) {
    const last = found.length - 1
    if (e.key === 'ArrowDown') setAt(Math.min(at + 1, last))
    else if (e.key === 'ArrowUp') setAt(Math.max(at - 1, 0))
    else if (e.key === 'Home' && !searches) setAt(0)
    else if (e.key === 'End' && !searches) setAt(last)
    else if ((e.key === 'Enter' && !e.nativeEvent.isComposing) || (e.key === ' ' && !searches)) { if (found[at]) onPick(found[at].id) }
    else return
    e.preventDefault()
  }
  const active = found.length ? `${id}-${at}` : undefined
  const all = (
    <div ref={list} id={id} role="listbox" aria-label={label} className="choice-options" tabIndex={-1} {...(!searches && { 'aria-activedescendant': active, onKeyDown: onKey })}>
      {groupsIn(found).map((g) => (
        <div key={g.first} role="group" aria-label={g.name || undefined}>
          {g.name && <p>{g.name}</p>}
          {g.some.map((x, n) => (
            <div key={x.id} id={`${id}-${g.first + n}`} role="option" aria-selected={x.id === chosen} aria-description={details && x.about} className={g.first + n === at ? 'at' : ''} title={details ? undefined : x.about} onPointerMove={() => setAt(g.first + n)} onClick={() => onPick(x.id)}>
              <span><b>{x.title}</b>{x.tag && <span className="tag">{x.tag}</span>}{x.about && !details && <small>{x.about}</small>}</span>
              {x.id === chosen && <Icon name="check" />}
            </div>
          ))}
        </div>
      ))}
      {!found.length && <p className="muted">Nothing matches “{text}”.</p>}
    </div>
  )
  return (
    <>
      {searches && (
        <label className="search"><Icon name="search" />
          <input ref={input} type="search" role="combobox" placeholder="Search" aria-label={`Search: ${label}`} aria-expanded aria-controls={id} aria-activedescendant={active} autoComplete="off" spellCheck={false} value={text} onChange={(e) => { setText(e.target.value); setAt(0) }} onKeyDown={onKey} />
        </label>
      )}
      {details ? <div className="choice-both">{all}<div key={found[at]?.id} className="choice-details">{found[at] && details(found[at].id)}</div></div> : all}
    </>
  )
}
