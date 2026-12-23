import { formatBuilt } from '../../shared/format'
import { Dialog } from '../../shared/ui'
import { SHORTCUTS, useLayout } from './shortcuts'

const MOUSE = [
  ['Drag', 'Zoom to a rectangle. Over several lanes, or in X or Y mode, to a range. Esc gives it up'],
  ['Wheel', 'Zoom the time at the pointer. In Y mode, the lane'],
  ['Shift Wheel', 'Move in time, also with Shift+drag'],
  ['Hold the right button', 'Move the view: sideways, up and down, or both'],
  ['Double-click', 'Show the whole recording'],
  ['Click', 'Select a curve, with Ctrl several'],
  ['Hold a probe', 'Move it, and read the signal closest to the pointer. With the middle button too, move both'],
  ['Wheel on an axis', 'Scale it. Drag moves it, a double-click fits it'],
]

export function ShortcutHelp() {
  const open = useLayout((s) => s.help)
  return (
    <Dialog title="Keyboard and mouse" className="shortcuts" open={open} onClose={() => useLayout.setState({ help: false })}>
      <p>These are the keys of the Graphic Window in CANape 24, except for the group “Only in this viewer”. P1 is the measurement cursor, P2 the difference cursor.</p>
      <div className="shortcut-groups">
        {Object.entries(SHORTCUTS).map(([title, commands]) => (
          <Section key={title} title={title} rows={Object.values(commands).map((c) => [c.show, c.label])} />
        ))}
        <Section title="Mouse over the graph" rows={MOUSE} whole />
      </div>
      <p className="muted small">Version of {formatBuilt(__BUILT__)}</p>
    </Dialog>
  )
}

function Section({ title, rows, whole }: { title: string; rows: string[][]; whole?: boolean }) {
  return (
    <section>
      <h3>{title}</h3>
      <dl>
        {rows.map(([keys, label]) => (
          <div key={keys}><dt>{(whole ? [keys!] : keys!.split(' ')).map((k, i) => <kbd key={i}>{k}</kbd>)}</dt><dd>{label}</dd></div>
        ))}
      </dl>
    </section>
  )
}
