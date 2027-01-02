import { useEffect } from 'react'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { Bookmark, SignalInfo } from '../../api/types'
import { stepEvent } from '../analysis/events'
import { openFeedback } from '../feedback/state'
import { toggleGrid } from '../graph/grid'
import { nextBase } from '../graph/numbers'
import { betweenProbes, fit, fitBetweenProbes, goHome, goToData, moveCurves, roundAxes, saveHome, stackSignals, zoom } from '../graph/scaling'
import { togglePlay } from '../analysis/play'
import type { Pin } from '../trace/pins'
import { partsOf } from './data'
import { stepFile } from './openFiles'
import { chooseSignals } from './signalFile'
import { type ProbeName, PROBES, useWorkspace } from './store'

export type BottomPanel = 'trace' | 'statistics' | 'events' | 'table' | 'bookmarks' | 'histogram' | 'spectrum' | 'xy' | 'vehicle' | 'video' | 'bus' | 'diagnostics' | 'assistant'

/** A computed signal that was proposed, for the user to check. */
export interface FormulaDraft { name: string; unit: string; formula: string; inputs: Record<string, string> }

/** Signals whose properties are open, and the legend row next to which they are shown. */
interface Styling { ids: string[]; x: number; top: number; bottom: number }

interface Layout {
  measurementId: string
  canLog: boolean
  list: boolean
  bottom: BottomPanel | null
  together: boolean // the vehicle and the video next to each other, when one of them is open
  help: boolean
  guide: string | null // the topic
  time: boolean
  palette: boolean
  displays: boolean
  live: boolean // the menu to work together with others
  exporting: boolean
  changing: 'edit' | 'made' | null // a new recording with changes, or how this one was made
  filming: boolean
  computing: { signal: SignalInfo | null; draft?: FormulaDraft } | null // null inside: a new one, which can have a draft
  comparing: boolean
  opening: boolean // more files next to this one
  marking: { bookmark: Bookmark | null } | null // as above
  listed: string | null // recording whose signals are in the list, null: the open one
  notice: string | null
  toast: string | null // goes away by itself
  styling: Styling | null
  legend: number | null // its width, when it was dragged
  pins: Pin[] // rows of the trace that stay at the top
  tracing: { messages: string[] | null; t_ns: number } | null // what the trace shall show: this time, and only these messages
}
const closed = { together: false, help: false, guide: null, time: false, palette: false, displays: false, live: false, exporting: false, changing: null, filming: false, computing: null, comparing: false, opening: false, legend: null, marking: null, listed: null, notice: null, toast: null, styling: null, pins: [], tracing: null }

export const isMoving = (panel: BottomPanel | null) => panel === 'vehicle' || panel === 'video'

/** What is open around the graph. */
export const useLayout = create<Layout>()(() => ({ measurementId: '', canLog: false, list: true, bottom: null, ...closed }))
export const openRecording = (measurementId: string, canLog: boolean) =>
  useLayout.setState({ measurementId, canLog, bottom: canLog ? 'trace' : 'statistics', ...closed })

type State = ReturnType<typeof useWorkspace.getState>
interface Shortcut {
  label: string
  show: string // the keys as people read them, separated by a space
  keys: string[] // KeyboardEvent.key in lower case, after ctrl+, alt+ and shift+ in this order
  run: (s: State) => void
}

const span = (s: State) => s.view!.end - s.view!.start

/** As in CANape, the keys only move probes that are switched on. */
const isOn = (s: State, name: ProbeName) => PROBES.indexOf(name) < s.probeCount

/** Moves probes by a part of the view, at least by 1 ns, and keeps their distance. */
function moveProbes(s: State, part: number, names: ProbeName[]) {
  if (!names.every((n) => isOn(s, n))) return
  const times = names.map((n) => s.probes![n])
  const wanted = Math.sign(part) * Math.max(span(s) * Math.abs(part), 1)
  const step = Math.min(Math.max(wanted, s.full!.start - Math.min(...times)), s.full!.end - Math.max(...times))
  names.forEach((n) => s.setProbe(n, s.probes![n] + step))
  useWorkspace.getState().showProbe()
}

const inView = (s: State, t: number) => t >= s.view!.start && t <= s.view!.end

/** P1 alone, or off. When it comes, it is always in the view. */
function oneProbe(s: State) {
  if (s.probeCount === 1) return s.setProbeCount(0)
  s.setProbeCount(1)
  if (!inView(s, s.probes!.p1)) s.setProbe('p1', s.view!.start + span(s) / 2)
}

/** P1 and P2, or both off. When they come, one outside the view goes to the free half of it. */
function twoProbes(s: State) {
  if (s.probeCount === 2) return s.setProbeCount(0)
  const { p1, p2 } = s.probes!
  const beside = (t: number) => s.view!.start + span(s) * (t < s.view!.start + span(s) / 2 ? 0.75 : 0.25)
  const first = inView(s, p1) ? p1 : inView(s, p2) ? beside(p2) : s.view!.start + span(s) * 0.25
  s.setProbe('p2', inView(s, p2) ? p2 : beside(first))
  s.setProbe('p1', first)
}

function jump(s: State, name: ProbeName, t: number) {
  if (!isOn(s, name)) return
  s.setProbe(name, t)
  useWorkspace.getState().showProbe()
}

/** Moves the active probe to the neighbouring sample of the selected (or first) signal. */
function stepSample(s: State, forward: boolean) {
  const id = s.active ?? s.panes[0]?.signals[0]
  if (!id || !isOn(s, s.activeProbe)) return
  const [part] = partsOf(useLayout.getState().measurementId, [id], s.signals, s.compared)
  api.step(part!.id, id, s.probes![s.activeProbe] - part!.offset, forward).then(({ t_ns }) => {
    if (t_ns !== null) jump(useWorkspace.getState(), s.activeProbe, t_ns + part!.offset)
  }).catch(() => {}) // not read yet, or the connection is gone: the graph already says so
}

/** Selected signals only, or all again. Without a selection, the first signal is selected. */
function showSelected(s: State, show: State['show']) {
  if (s.show !== show && !s.active) s.selectNext(1)
  useWorkspace.setState({ show: s.show === show ? 'all' : show })
}

/** Properties of a signal. A selected one takes the other selected signals with it. */
export function openStyle(id: string) {
  const { selected } = useWorkspace.getState()
  const row = document.querySelector(`.legend-row[data-signal="${CSS.escape(id)}"]`)?.getBoundingClientRect()
  const ids = selected.includes(id) ? [id, ...selected.filter((x) => x !== id)] : [id]
  if (row) useLayout.setState({ styling: { ids, x: row.left + 22, top: row.top, bottom: row.bottom } })
}

const both: ProbeName[] = ['p1', 'p2']
const arrows = (keys: string, label: string, left: string, move: (s: State, sign: -1 | 1) => void) => ({
  back: { label: `${label} left`, show: `${keys} ←`.trim(), keys: [`${left}arrowleft`], run: (s: State) => move(s, -1) },
  on: { label: `${label} right`, show: `${keys} →`.trim(), keys: [`${left}arrowright`], run: (s: State) => move(s, 1) },
})
const p1 = arrows('Ctrl', 'Move P1', 'ctrl+', (s, sign) => moveProbes(s, sign * 0.001, ['p1']))
const p1Far = arrows('Ctrl Alt', 'Move P1 ten steps', 'ctrl+alt+', (s, sign) => moveProbes(s, sign * 0.01, ['p1']))
const p2 = arrows('Shift', 'Move P2', 'shift+', (s, sign) => moveProbes(s, sign * 0.001, ['p2']))
const p2Far = arrows('Shift Alt', 'Move P2 ten steps', 'alt+shift+', (s, sign) => moveProbes(s, sign * 0.01, ['p2']))
const pair = arrows('Ctrl Shift', 'Move P1 and P2', 'ctrl+shift+', (s, sign) => moveProbes(s, sign * 0.001, both))
const view = arrows('', 'Move the view', '', (s, sign) => s.pan(sign * 0.1))

/**
 * Every command of the graph, for the keys, the toolbar and the help window. The keys are
 * those of the Graphic Window in CANape 24 (help.vector.com/CANape/24, "Keyboard operation"
 * and "All key combinations"). P1 is its measurement cursor and P2 its difference cursor.
 */
export const SHORTCUTS = {
  Scaling: {
    fit: { label: 'Fit signals', show: 'F', keys: ['f'], run: fit },
    fitBetween: { label: 'Fit to the time between P1 and P2', show: 'Shift F', keys: ['shift+f'], run: fitBetweenProbes },
    data: { label: 'Go to the data of the selected signals, or of all', show: 'Shift G', keys: ['shift+g'], run: goToData },
    stack: { label: 'Stack signals on top of each other', show: 'B', keys: ['b'], run: stackSignals },
    zoomIn: { label: 'Zoom in', show: 'E', keys: ['e'], run: () => zoom(0.5) },
    zoomOut: { label: 'Zoom out', show: 'D', keys: ['d'], run: () => zoom(2) },
    undo: { label: 'Undo zoom', show: 'Backspace', keys: ['backspace'], run: (s) => s.back() },
    original: { label: 'Back to the original scaling', show: 'Shift Backspace', keys: ['shift+backspace'], run: (s) => s.rescale({ view: s.full, yRanges: {}, bands: {} }) },
    saveHome: { label: 'Save this scaling as home', show: 'K', keys: ['k'], run: saveHome },
    home: { label: 'Go to the home scaling', show: 'H', keys: ['h'], run: goHome },
    round: { label: 'Round the Y axis limits', show: 'R', keys: ['r'], run: roundAxes },
    time: { label: 'Enter the time axis limits', show: 'T', keys: ['t'], run: () => useLayout.setState({ time: true }) },
  },
  'What scaling changes': {
    x: { label: 'X mode: the time only', show: 'X', keys: ['x'], run: () => useWorkspace.setState({ axisMode: 'x' }) },
    y: { label: 'Y mode: the Y axes only', show: 'Y', keys: ['y'], run: () => useWorkspace.setState({ axisMode: 'y' }) },
    xy: { label: 'XY mode: both', show: 'Z', keys: ['z'], run: () => useWorkspace.setState({ axisMode: 'xy' }) },
    single: {
      label: 'Single-signal mode: selected signals', show: 'O', keys: ['o'],
      run: (s) => { if (!s.active) s.selectNext(1); useWorkspace.setState({ single: true }) },
    },
    multi: { label: 'Multi-signal mode: all signals', show: 'A', keys: ['a'], run: () => useWorkspace.setState({ single: false }) },
  },
  Move: {
    earlier: view.back,
    later: view.on,
    up: { label: 'Move the view up', show: '↑', keys: ['arrowup'], run: () => moveCurves(-0.1, true) },
    down: { label: 'Move the view down', show: '↓', keys: ['arrowdown'], run: () => moveCurves(0.1, true) },
    pageUp: { label: 'Move the view one page up', show: 'PageUp', keys: ['pageup'], run: () => moveCurves(-1, true) },
    pageDown: { label: 'Move the view one page down', show: 'PageDown', keys: ['pagedown'], run: () => moveCurves(1, true) },
    curveUp: { label: 'Move the signals up', show: 'Shift ↑', keys: ['shift+arrowup'], run: () => moveCurves(0.1) },
    curveDown: { label: 'Move the signals down', show: 'Shift ↓', keys: ['shift+arrowdown'], run: () => moveCurves(-0.1) },
    curveUpFine: { label: 'Move the signals up by 1%', show: 'Shift Alt ↑', keys: ['alt+shift+arrowup'], run: () => moveCurves(0.01) },
    curveDownFine: { label: 'Move the signals down by 1%', show: 'Shift Alt ↓', keys: ['alt+shift+arrowdown'], run: () => moveCurves(-0.01) },
  },
  Cursors: {
    cursor: {
      label: 'P1 on or off', show: '.', keys: ['.'], run: oneProbe,
    },
    cursors: {
      label: 'P1 and P2 on or off', show: ',', keys: [','], run: twoProbes,
    },
    p1Left: p1.back, p1Right: p1.on, p1FarLeft: p1Far.back, p1FarRight: p1Far.on,
    p2Left: p2.back, p2Right: p2.on, p2FarLeft: p2Far.back, p2FarRight: p2Far.on,
    pairLeft: pair.back, pairRight: pair.on,
    p1Start: { label: 'P1 to the start', show: 'Ctrl Home', keys: ['ctrl+home'], run: (s) => jump(s, 'p1', s.full!.start) },
    p1End: { label: 'P1 to the end', show: 'Ctrl End', keys: ['ctrl+end'], run: (s) => jump(s, 'p1', s.full!.end) },
    p2Start: { label: 'P2 to the start', show: 'Shift Home', keys: ['shift+home'], run: (s) => jump(s, 'p2', s.full!.start) },
    p2End: { label: 'P2 to the end', show: 'Shift End', keys: ['shift+end'], run: (s) => jump(s, 'p2', s.full!.end) },
  },
  'Signals and display': {
    selectAll: { label: 'Select all signals', show: 'Ctrl A', keys: ['ctrl+a'], run: (s) => s.selectAll() },
    next: { label: 'Next signal, in single-signal mode', show: 'Tab', keys: ['tab'], run: (s) => s.selectNext(1) },
    previous: { label: 'Previous signal', show: 'Shift Tab', keys: ['shift+tab'], run: (s) => s.selectNext(-1) },
    rowUp: { label: 'Move the signal up in the legend', show: 'Alt ↑', keys: ['alt+arrowup'], run: (s) => s.reorder(-1) },
    rowDown: { label: 'Move the signal down in the legend', show: 'Alt ↓', keys: ['alt+arrowdown'], run: (s) => s.reorder(1) },
    toggle: { label: 'Hide or show the selected signals', show: 'Space', keys: [' '], run: (s) => s.setVisible(s.selected, !s.selected.some((id) => s.signals[id]!.visible)) },
    properties: { label: 'Properties of the selected signals', show: 'Alt Enter', keys: ['alt+enter'], run: (s) => s.active && openStyle(s.active) },
    only: { label: 'Show only the selected signals', show: '−', keys: ['-'], run: (s) => showSelected(s, 'only') },
    color: { label: 'Only the selected signals in color', show: 'Shift −', keys: ['shift+-', '_'], run: (s) => showSelected(s, 'color') },
    marks: { label: 'Sample points of the selected signals on or off', show: 'M', keys: ['m'], run: (s) => s.toggleSamples() },
    base: { label: 'Decimal, hexadecimal or binary numbers of the selected signals, or of all', show: 'Shift X', keys: ['shift+x'], run: nextBase },
    grid: { label: 'Show or hide the grid', show: 'G', keys: ['g'], run: toggleGrid },
    axes: { label: 'Show or hide the Y axes', show: 'V', keys: ['v'], run: (s) => useWorkspace.setState({ yAxis: !s.yAxis }) },
    list: { label: 'Collapse or show the signal list', show: 'Ctrl Enter', keys: ['ctrl+enter'], run: () => useLayout.setState((x) => ({ list: !x.list })) },
    help: { label: 'Help', show: 'F1', keys: ['f1', '?'], run: () => useLayout.setState((x) => ({ help: !x.help })) },
  },
  'Only in this viewer': {
    palette: { label: 'Find a command or a signal', show: 'Ctrl K', keys: ['ctrl+k'], run: () => useLayout.setState({ palette: true }) },
    displays: { label: 'Save or open a display', show: 'S', keys: ['s'], run: () => useLayout.setState((x) => ({ displays: !x.displays })) },
    live: { label: 'Collaborate: work on this recording together', show: 'Shift J', keys: ['shift+j'], run: () => useLayout.setState((x) => ({ live: !x.live })) },
    compute: { label: 'New computed signal', show: 'U', keys: ['u'], run: () => useLayout.setState({ computing: { signal: null } }) },
    guide: { label: 'Guide: how to use this viewer', show: 'Shift F1', keys: ['shift+f1'], run: () => useLayout.setState({ guide: 'start' }) },
    feedback: { label: 'Feedback: report a problem or request a feature', show: 'F2', keys: ['f2'], run: () => openFeedback() },
    import: { label: 'Import a signal list', show: 'Shift W', keys: ['shift+w'], run: chooseSignals },
    export: { label: 'Export signals, or the list of them', show: 'W', keys: ['w'], run: (s) => s.panes.length && useLayout.setState({ exporting: true }) },
    change: { label: 'Change this log', show: 'Shift E', keys: ['shift+e'], run: () => useLayout.getState().canLog && useLayout.setState({ changing: 'edit' }) },
    compare: { label: 'Compare with another recording', show: 'Shift A', keys: ['shift+a'], run: () => useLayout.setState({ comparing: true }) },
    openFiles: { label: 'Open more files next to this one', show: 'Shift O', keys: ['shift+o'], run: () => useLayout.setState({ opening: true }) },
    nextFile: { label: 'Show the next open file', show: 'Alt PageDown', keys: ['alt+pagedown'], run: () => stepFile(1) },
    lastFile: { label: 'Show the previous open file', show: 'Alt PageUp', keys: ['alt+pageup'], run: () => stepFile(-1) },
    bookmark: { label: 'New bookmark at P1, or from P1 to P2', show: 'Shift B', keys: ['shift+b'], run: () => useLayout.setState({ marking: { bookmark: null } }) },
    image: { label: 'Save the graph as an image', show: 'Shift S', keys: ['shift+s'], run: (s) => s.panes.length && void import('../graph/image').then((x) => x.saveImage()) },
    copyImage: { label: 'Copy the graph as an image', show: 'Shift C', keys: ['shift+c'], run: (s) => s.panes.length && void import('../graph/image').then((x) => x.copyImage()) },
    video: { label: 'Save a video: P1 moves through the signals', show: 'Shift R', keys: ['shift+r'], run: (s) => s.panes.length && useLayout.setState({ filming: true }) },
    xyPlot: { label: 'XY plot', show: 'J', keys: ['j'], run: () => useLayout.setState((x) => ({ bottom: x.bottom === 'xy' ? null : 'xy' })) },
    table: { label: 'Samples as a table', show: 'Shift L', keys: ['shift+l'], run: () => useLayout.setState((x) => ({ bottom: x.bottom === 'table' ? null : 'table' })) },
    histogram: { label: 'Histogram: how long a signal had which values', show: 'Shift H', keys: ['shift+h'], run: () => useLayout.setState((x) => ({ bottom: x.bottom === 'histogram' ? null : 'histogram' })) },
    spectrum: { label: 'Spectrum: the frequencies in a signal', show: 'Shift Q', keys: ['shift+q'], run: () => useLayout.setState((x) => ({ bottom: x.bottom === 'spectrum' ? null : 'spectrum' })) },
    vehicle: { label: 'Vehicle from above', show: 'Shift V', keys: ['shift+v'], run: () => useLayout.setState((x) => ({ bottom: x.bottom === 'vehicle' ? null : 'vehicle' })) },
    watch: { label: 'Video of the recording', show: 'Shift M', keys: ['shift+m'], run: () => useLayout.setState((x) => ({ bottom: x.bottom === 'video' ? null : 'video' })) },
    together: {
      label: 'Vehicle and video side by side', show: 'Shift P', keys: ['shift+p'],
      run: () => useLayout.setState((x) => (isMoving(x.bottom) ? { together: !x.together } : { bottom: 'vehicle', together: true })),
    },
    assistant: { label: 'AI Assistant: ask about the causes of events in this recording', show: 'Shift K', keys: ['shift+k'], run: () => useLayout.setState((x) => ({ bottom: x.bottom === 'assistant' ? null : 'assistant' })) },
    play: { label: 'Play or pause: P1 moves automatically', show: 'Shift Space', keys: ['shift+ '], run: togglePlay },
    sampleBack: { label: 'Probe to the previous sample', show: '<', keys: ['<'], run: (s) => stepSample(s, false) },
    sampleOn: { label: 'Probe to the next sample', show: '>', keys: ['>'], run: (s) => stepSample(s, true) },
    nextEvent: { label: 'Go to the next event', show: 'N', keys: ['n'], run: () => stepEvent(1) },
    lastEvent: { label: 'Go to the previous event', show: 'Shift N', keys: ['shift+n'], run: () => stepEvent(-1) },
    p1: { label: 'Use P1 for these keys', show: '1', keys: ['1'], run: (s) => s.setActiveProbe('p1') },
    p2: { label: 'Use P2 for these keys', show: '2', keys: ['2'], run: (s) => s.setActiveProbe('p2') },
    center: {
      label: 'Center the view on the probe', show: 'C', keys: ['c'],
      run: (s) => { const t = s.probes![s.activeProbe]; if (isOn(s, s.activeProbe)) s.rescale({ view: { start: t - span(s) / 2, end: t + span(s) / 2 } }) },
    },
    between: {
      label: 'Zoom to the time between P1 and P2', show: 'I', keys: ['i'],
      run: (s) => {
        const view = betweenProbes(s)
        if (view) s.rescale({ view })
      },
    },
    lanes: {
      label: 'Separate lanes, or one lane', show: 'L', keys: ['l'],
      run: (s) => (s.panes.every((p) => p.signals.length === 1) ? s.overlay() : s.stack()),
    },
    remove: { label: 'Remove the selected signals', show: 'Delete', keys: ['delete'], run: (s) => s.removeSelected() },
    clear: { label: 'Remove all signals', show: 'Shift Delete', keys: ['shift+delete'], run: (s) => s.clear() },
    restore: { label: 'Restore the signals removed last', show: 'Ctrl Z', keys: ['ctrl+z'], run: (s) => s.restore() },
    // Ctrl T in CANape, but every browser opens a new tab with it.
    invert: { label: 'Invert the selection (Ctrl T in CANape)', show: 'Shift T', keys: ['shift+t'], run: (s) => s.invertSelection() },
    deselect: { label: 'Clear the selection', show: 'Esc', keys: ['escape'], run: (s) => s.select(null) },
    search: {
      label: 'Search signals', show: '/', keys: ['/'],
      run: () => { useLayout.setState({ list: true }); setTimeout(() => document.querySelector<HTMLInputElement>('.explorer .search input')?.focus()) },
    },
    panel: {
      label: 'Show or hide the lower panel', show: 'P', keys: ['p'],
      run: () => useLayout.setState((x) => ({ bottom: x.bottom ? null : x.canLog ? 'trace' : 'statistics' })),
    },
  },
} as const satisfies Record<string, Record<string, Shortcut>>

type Groups = typeof SHORTCUTS
export type Command = { [G in keyof Groups]: keyof Groups[G] }[keyof Groups]

const COMMANDS = Object.assign({}, ...Object.values(SHORTCUTS)) as Record<Command, Shortcut>
export const allCommands = () => Object.entries(COMMANDS) as [Command, Shortcut][]
const BY_KEY = new Map(Object.values(COMMANDS).flatMap((c) => c.keys.map((k) => [k, c] as const)))
// Before the first signal is read, the length of a recording can be unknown.
const ALWAYS = new Set([COMMANDS.help, COMMANDS.guide, COMMANDS.feedback, COMMANDS.import, COMMANDS.list, COMMANDS.search, COMMANDS.panel, COMMANDS.palette, COMMANDS.displays, COMMANDS.live, COMMANDS.compute, COMMANDS.assistant, COMMANDS.change, COMMANDS.compare, COMMANDS.openFiles, COMMANDS.nextFile, COMMANDS.lastFile, COMMANDS.xyPlot, COMMANDS.table, COMMANDS.histogram, COMMANDS.spectrum, COMMANDS.vehicle, COMMANDS.watch, COMMANDS.together])

function execute(command: Shortcut) {
  const s = useWorkspace.getState()
  if (ALWAYS.has(command) || (s.view && s.probes)) command.run(s)
}

export const run = (command: Command) => execute(COMMANDS[command])

/** Text for the button of a command, with its key. */
export const hint = (command: Command) => `${COMMANDS[command].label} (${COMMANDS[command].show.replaceAll(' ', '+')})`

type Press = Pick<KeyboardEvent, 'key' | 'ctrlKey' | 'altKey' | 'shiftKey'>

/** The command of a key. Shift is also needed to type some characters, such as "?" or "<". */
export function commandFor({ key, ctrlKey, altKey, shiftKey }: Press): Shortcut | undefined {
  const name = `${ctrlKey ? 'ctrl+' : ''}${altKey ? 'alt+' : ''}`
  const plain = key.toLowerCase()
  const exact = BY_KEY.get(`${name}${shiftKey ? 'shift+' : ''}${plain}`)
  return exact ?? (shiftKey && key.length === 1 ? BY_KEY.get(name + plain) : undefined)
}

export function useShortcuts() {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement
      const command = e.metaKey && e.key === 'k' ? COMMANDS.palette : commandFor(e) // Cmd K on a Mac
      if (!command || (e.metaKey && command !== COMMANDS.palette)) return
      if (target.closest('input, select, textarea, [role=grid], .code-pane') && command !== COMMANDS.palette) return
      if (document.querySelector('dialog[open]') && !(useLayout.getState().help && command === COMMANDS.help)) return
      // On a focused button, Tab and Space keep their meaning for people who work without a mouse.
      const own = command === COMMANDS.next || command === COMMANDS.previous || command === COMMANDS.toggle
      if (own && target !== document.body) return
      if ((command === COMMANDS.next || command === COMMANDS.previous) && !useWorkspace.getState().single) return
      execute(command)
      e.preventDefault()
    }
    // After a click with the mouse the keys belong to the graph again, not to the button.
    const release = (e: MouseEvent) => { if (e.detail > 0) (e.target as Element).closest<HTMLElement>('button')?.blur() }
    // A click on a probe or the overview keeps the focus where it was, for example in the search. Then keys would be typed there.
    const leaveField = (e: PointerEvent) => {
      const target = e.target as Element
      if (target.closest('.graph') && !target.closest('input, select, textarea, label')) (document.activeElement as HTMLElement | null)?.blur()
    }
    addEventListener('keydown', onKey)
    addEventListener('pointerdown', leaveField, true)
    addEventListener('click', release)
    return () => { removeEventListener('keydown', onKey); removeEventListener('pointerdown', leaveField, true); removeEventListener('click', release) }
  }, [])
}
