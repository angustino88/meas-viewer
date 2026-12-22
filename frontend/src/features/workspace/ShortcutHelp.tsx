import { useEffect, useRef } from 'react'
import { IconButton } from '../../shared/ui'
import { SHORTCUTS, useLayout } from './shortcuts'

const MOUSE = [
  ['Wheel', 'Zoom at the pointer'],
  ['Drag', 'Zoom to a time range'],
  ['Shift Wheel', 'Move in time, also with Shift+drag'],
  ['Double-click', 'Show the whole recording'],
  ['Click', 'Select the curve under the pointer'],
  ['Wheel on an axis', 'Scale it. Drag moves it, a double-click fits it'],
]

export function ShortcutHelp() {
  const open = useLayout((s) => s.help)
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { if (open) dialog.current!.showModal(); else dialog.current!.close() }, [open])
  const close = () => useLayout.setState({ help: false })
  return (
    <dialog ref={dialog} className="shortcuts" aria-labelledby="shortcuts-title" onClose={close} onClick={(e) => { if (e.target === e.currentTarget) close() }}>
      <div>
        <header>
          <h2 id="shortcuts-title">Keyboard and mouse</h2>
          <IconButton icon="close" label="Close" onClick={close} />
        </header>
        <div className="shortcut-groups">
          {Object.entries(SHORTCUTS).map(([title, commands]) => (
            <Section key={title} title={title} rows={Object.values(commands).map((c) => [c.show, c.label])} />
          ))}
          <Section title="Mouse over the graph" rows={MOUSE} whole />
        </div>
      </div>
    </dialog>
  )
}

function Section({ title, rows, whole }: { title: string; rows: string[][]; whole?: boolean }) {
  return (
    <section>
      <h3>{title}</h3>
      <dl>
        {rows.map(([keys, label]) => (
          <div key={keys}><dt>{(whole ? [keys!] : keys!.split(' ')).map((k) => <kbd key={k}>{k}</kbd>)}</dt><dd>{label}</dd></div>
        ))}
      </dl>
    </section>
  )
}
