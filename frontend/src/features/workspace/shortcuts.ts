import { useEffect } from 'react'
import { create } from 'zustand'
import { api } from '../../api/client'
import { currentY, scaleKey } from '../graph/scales'
import { drawn } from './data'
import { useWorkspace, yKey } from './store'

export type BottomPanel = 'trace' | 'statistics'

/** What is open around the graph. */
export const useLayout = create<{ measurementId: string; canLog: boolean; list: boolean; bottom: BottomPanel | null; help: boolean }>()(
  () => ({ measurementId: '', canLog: false, list: true, bottom: null, help: false }),
)

type State = ReturnType<typeof useWorkspace.getState>
interface Shortcut {
  label: string
  show: string // the keys as people read them, separated by a space
  keys: string[] // KeyboardEvent.key in lower case, with "shift+" in front where it matters
  run: (s: State) => void
}

const span = (s: State) => s.view!.end - s.view!.start
const moveProbe = (s: State, part: number) =>
  s.setProbe(s.activeProbe, s.probes![s.activeProbe] + Math.sign(part) * Math.max(span(s) * Math.abs(part), 1))

/** Moves the active probe to the neighbouring sample of the selected (or first) signal. */
function stepSample(s: State, forward: boolean) {
  const id = s.active ?? s.panes[0]?.signals[0]
  if (!id) return
  api.step(useLayout.getState().measurementId, id, s.probes![s.activeProbe], forward).then(({ t_ns }) => {
    if (t_ns === null) return
    useWorkspace.getState().setProbe(s.activeProbe, t_ns)
    useWorkspace.getState().showProbe()
  }).catch(() => {}) // not read yet, or the connection is gone: the graph already says so
}

/** Moves (in parts of its height) or scales the Y axis of the selected signal. */
function changeY(s: State, shift: number, factor: number) {
  const pane = s.panes.find((p) => p.signals.includes(s.active ?? ''))
  if (!pane) return
  const key = yKey(pane.id, scaleKey({ ...s.signals[s.active!]!, ...drawn.get(s.active!) }))
  const now = currentY.get(key)
  if (!now) return
  const height = now[1] - now[0]
  const middle = (now[0] + now[1]) / 2 + shift * height
  s.setY(key, [middle - (height * factor) / 2, middle + (height * factor) / 2])
}

/** Every command of the graph, for the keys, the toolbar and the help window. */
export const SHORTCUTS = {
  Time: {
    zoomIn: { label: 'Zoom in', show: '+', keys: ['+', '='], run: (s) => s.zoom(0.5) },
    zoomOut: { label: 'Zoom out', show: '−', keys: ['-'], run: (s) => s.zoom(2) },
    fit: { label: 'Show the whole recording', show: 'F', keys: ['f'], run: (s) => s.fit() },
    back: { label: 'Back to the previous view', show: 'Backspace', keys: ['backspace'], run: (s) => s.back() },
    earlier: { label: 'Move the view back', show: 'PageUp', keys: ['pageup'], run: (s) => s.pan(-0.5) },
    later: { label: 'Move the view forward', show: 'PageDown', keys: ['pagedown'], run: (s) => s.pan(0.5) },
    start: { label: 'Go to the start', show: 'Home', keys: ['home'], run: (s) => s.setView({ start: 0, end: span(s) }) },
    end: { label: 'Go to the end', show: 'End', keys: ['end'], run: (s) => s.setView({ start: s.full!.end - span(s), end: s.full!.end }) },
  },
  Signals: {
    previous: { label: 'Select the previous signal', show: '↑', keys: ['arrowup'], run: (s) => s.selectNext(-1) },
    next: { label: 'Select the next signal', show: '↓', keys: ['arrowdown'], run: (s) => s.selectNext(1) },
    deselect: { label: 'Select nothing', show: 'Esc', keys: ['escape'], run: (s) => s.select(null) },
    hide: { label: 'Hide or show the selected signal', show: 'H', keys: ['h'], run: (s) => s.active && s.toggle(s.active) },
    isolate: { label: 'Only the selected signal, or all again', show: 'O', keys: ['o'], run: (s) => s.active && s.isolate(s.active) },
    remove: { label: 'Remove the selected signal', show: 'Delete', keys: ['delete'], run: (s) => s.active && s.remove(s.active) },
    clear: { label: 'Remove all signals', show: 'Shift Delete', keys: ['shift+delete'], run: (s) => s.clear() },
    lanes: {
      label: 'Separate lanes, or one lane', show: 'L', keys: ['l'],
      run: (s) => (s.panes.every((p) => p.signals.length === 1) ? s.overlay() : s.stack()),
    },
    samples: { label: 'Show or hide sample points', show: 'S', keys: ['s'], run: (s) => s.toggleSamples() },
  },
  Probes: {
    p1: { label: 'Select P1', show: '1', keys: ['1'], run: (s) => s.setActiveProbe('p1') },
    p2: { label: 'Select P2', show: '2', keys: ['2'], run: (s) => s.setActiveProbe('p2') },
    left: { label: 'Move the probe left', show: '←', keys: ['arrowleft'], run: (s) => moveProbe(s, -0.001) },
    right: { label: 'Move the probe right', show: '→', keys: ['arrowright'], run: (s) => moveProbe(s, 0.001) },
    farLeft: { label: 'Move it left in large steps', show: 'Shift ←', keys: ['shift+arrowleft'], run: (s) => moveProbe(s, -0.02) },
    farRight: { label: 'Move it right in large steps', show: 'Shift →', keys: ['shift+arrowright'], run: (s) => moveProbe(s, 0.02) },
    sampleBack: { label: 'Go to the previous sample', show: ',', keys: [','], run: (s) => stepSample(s, false) },
    sampleOn: { label: 'Go to the next sample', show: '.', keys: ['.'], run: (s) => stepSample(s, true) },
    center: {
      label: 'Center the view on the probe', show: 'C', keys: ['c'],
      run: (s) => { const t = s.probes![s.activeProbe]; s.setView({ start: t - span(s) / 2, end: t + span(s) / 2 }) },
    },
    bring: {
      label: 'Bring both probes into the view', show: 'B', keys: ['b'],
      run: (s) => { s.setProbe('p1', s.view!.start + span(s) * 0.25); s.setProbe('p2', s.view!.start + span(s) * 0.75) },
    },
    between: {
      label: 'Zoom to the time between P1 and P2', show: 'Z', keys: ['z'],
      run: (s) => {
        const [a, b] = [Math.min(s.probes!.p1, s.probes!.p2), Math.max(s.probes!.p1, s.probes!.p2)]
        if (b > a) s.setView({ start: a - (b - a) * 0.05, end: b + (b - a) * 0.05 })
      },
    },
  },
  'Y axis': {
    fitY: { label: 'Fit all Y axes', show: 'Y', keys: ['y'], run: (s) => s.fitY() },
    up: { label: 'Move the selected curve up', show: 'Shift ↑', keys: ['shift+arrowup'], run: (s) => changeY(s, -0.1, 1) },
    down: { label: 'Move the selected curve down', show: 'Shift ↓', keys: ['shift+arrowdown'], run: (s) => changeY(s, 0.1, 1) },
    taller: { label: 'Make the selected curve taller', show: 'Shift PageUp', keys: ['shift+pageup'], run: (s) => changeY(s, 0, 1 / 1.5) },
    flatter: { label: 'Make the selected curve flatter', show: 'Shift PageDown', keys: ['shift+pagedown'], run: (s) => changeY(s, 0, 1.5) },
  },
  Window: {
    search: {
      label: 'Search signals', show: '/', keys: ['/'],
      run: () => { useLayout.setState({ list: true }); setTimeout(() => document.querySelector<HTMLInputElement>('.explorer .search input')?.focus()) },
    },
    list: { label: 'Show or hide the signal list', show: 'N', keys: ['n'], run: () => useLayout.setState((x) => ({ list: !x.list })) },
    panel: {
      label: 'Show or hide the lower panel', show: 'P', keys: ['p'],
      run: () => useLayout.setState((x) => ({ bottom: x.bottom ? null : x.canLog ? 'trace' : 'statistics' })),
    },
    help: { label: 'Show the keyboard shortcuts', show: '?', keys: ['?'], run: () => useLayout.setState((x) => ({ help: !x.help })) },
  },
} as const satisfies Record<string, Record<string, Shortcut>>

type Groups = typeof SHORTCUTS
export type Command = { [G in keyof Groups]: keyof Groups[G] }[keyof Groups]

const COMMANDS: Record<string, Shortcut> = Object.assign({}, ...Object.values(SHORTCUTS))
const BY_KEY = new Map(Object.values(COMMANDS).flatMap((c) => c.keys.map((k) => [k, c] as const)))

const WINDOW = new Set<Shortcut>(Object.values(SHORTCUTS.Window))

function execute(command: Shortcut) {
  const s = useWorkspace.getState()
  // Before the first signal is read, the length of a recording can be unknown.
  if (WINDOW.has(command) || (s.view && s.probes)) command.run(s)
}

export const run = (command: Command) => execute(COMMANDS[command]!)

/** Text for the button of a command, with its key. */
export const hint = (command: Command) => `${COMMANDS[command]!.label} (${COMMANDS[command]!.show.replace(' ', '+')})`

/** The command of a key. Shift matters only where a command asks for it, as in "?" or "+". */
export function commandFor(key: string, shift: boolean): Shortcut | undefined {
  const name = key.toLowerCase()
  return (shift ? BY_KEY.get(`shift+${name}`) : undefined) ?? BY_KEY.get(name)
}

export function useShortcuts() {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement
      if (e.ctrlKey || e.metaKey || e.altKey || target.closest('input, select, textarea, [role=grid]')) return
      const command = commandFor(e.key, e.shiftKey)
      if (!command || (useLayout.getState().help && command !== COMMANDS.help)) return
      execute(command)
      e.preventDefault()
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [])
}
