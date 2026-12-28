import { useMutation } from '@tanstack/react-query'
import { createContext, type ReactNode, useContext, useDeferredValue, useEffect, useId, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { AiVehicle, Group, SensorOptions, SignalInfo, VehicleOptions, VehicleSetup as Setup } from '../../api/types'
import { download } from '../../shared/download'
import { Icon, IconButton, Notice } from '../../shared/ui'
import { LearnedDialog } from '../spaces/LearnedDialog'
import { canEdit, spaceOf, useSpaces } from '../spaces/spaces'
import { signalsOf } from '../workspace/compare'
import { AiWaiting } from './AiWaiting'
import { AiWhere } from './AiWhere'
import { askInputs, labelOf, missedOf, signalOf, useAi, withInputs } from './ai'
import { guideOf, unitProblem } from './inputGuide'
import { MeaningEditor } from './MeaningEditor'
import { AiRecording, SignalPicker } from './SignalPicker'
import { adjustText, canMove, chosenSignals, DASHBOARD_ROLES, type Draft, firstOffered, hasWheels, knownInputs, LAMP_OF, namesOf, offeredBy, offeredNames, partOf, ROLES, sameSetup, useVehicle } from './vehicle'
import { FUNCTION_NAMES, FUNCTIONS, type KindName, KINDS, type Side as LineSide, SIDES, valuesOf } from './vehicleInputs'
import {
  adjusted, inputFor, inputOf, isAround, isListed, isSensorName, keyFor, kindOf, MOST_SENSORS, newSensor, numbersOf, optionsOf, others, readKey, readMapping, sensorsOf, splitKey, without, withSuggestion, writeMapping,
} from './vehicleMap'

const MOST_BYTES = 2e6

/** Lets the user choose a mapping file. What it says is a draft, which is only kept with the button. */
function chooseMapping(groups: Group[], current: Draft, onError: (message: string | null) => void) {
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = '.csv,.txt,.tsv'
  input.onchange = async () => {
    const file = input.files?.[0]
    if (!file) return
    try {
      if (file.size > MOST_BYTES) throw new Error('This file is too large for a mapping.')
      const text = await file.text()
      if (text.includes('\0')) throw new Error('This is not a CSV file. In Excel, save it as “CSV UTF-8”.')
      const { draft, problems } = readMapping(text, groups, current.options)
      useVehicle.setState({ draft, offered: {}, problems, editing: true, path: null, camera: null }) // its gaps say nothing about the suggestions
      onError(null)
    } catch (e) { onError((e as Error).message) }
  }
  input.click()
}

/** What the user looks for among all inputs. `within`: the titles of the groups around, which count too, so “lamps low” finds the low beam. */
const Find = createContext<{ words: string[]; within: string }>({ words: [], within: '' })
const useFind = () => {
  const { words, within } = useContext(Find)
  return { finding: words.length > 0, fits: (...texts: (string | undefined)[]) => { const all = [within, ...texts].join(' ').toLowerCase(); return words.every((w) => all.includes(w)) } }
}
/** The input that is explained. Only one, or they would lie above each other. */
const Explained = createContext<[string | null, (id: string | null) => void]>([null, () => {}])
/** What is in it also has this title for the search. */
function Within({ title, children }: { title: string; children: ReactNode }) {
  const { words, within } = useContext(Find)
  return <Find value={useMemo(() => ({ words, within: `${within} ${title}` }), [words, within, title])}>{children}</Find>
}

/** Which signal is the speed, which one the brake, and which ones are around the car. */
export function VehicleSetup({ measurementId, groups, setup, current }: { measurementId: string; groups: Group[]; setup: Setup; current: Draft }) {
  const chosen = chosenSignals(current.signals, groups)
  const problems = useVehicle((s) => s.problems)
  const [error, setError] = useState<string | null>(null)
  const change = (draft: Partial<Draft>) => useVehicle.setState({ draft: { ...current, ...draft }, editing: true, ...(draft.signals && { path: null }) })
  const option = (options: Partial<VehicleOptions>) => change({ options: { ...current.options, ...options } })
  const [byAi, setByAi] = useState<AiVehicle | null>(null)
  const asked = useRef(0) // an answer that comes after the draft was closed must not open it again
  useEffect(() => () => { asked.current++ }, [])
  const close = () => { setLarge(false); setText(''); asked.current++; ai.reset(); setByAi(null); useVehicle.setState({ draft: null, offered: null, editing: false, problems: [] }) }
  const offered = useVehicle((s) => s.offered) ?? firstOffered(setup)
  const space = useSpaces().data?.find((w) => w.id === spaceOf(measurementId))
  const [listing, setListing] = useState(false)
  const [text, setText] = useState('')
  const typed = useDeferredValue(text) // there can be a hundred inputs for each sensor
  const find = useMemo(() => ({ words: typed.toLowerCase().split(/\s+/).filter(Boolean), within: '' }), [typed])
  const finding = find.words.length > 0
  // The same element is in the panel and above everything, so nothing is lost when it changes: open groups, and the AI that is still looking.
  const box = useRef<HTMLDialogElement>(null)
  const [large, setLarge] = useState(false)
  const explained = useState<string | null>(null)
  useEffect(() => { if (large) box.current!.showModal(); else box.current!.close() }, [large])
  const known = knownInputs(offered, current.signals)
  /** Another signal for these inputs. What a mapping changed at the old one does not count for it. */
  const put = (gone: (key: string) => boolean, signals: Record<string, string>) => { const rest = without(current, gone); change({ ...rest, signals: { ...rest.signals, ...signals } }) }
  const edit = (key: string, label: string) => <MeaningEditor key={`${key} ${current.signals[key]}`} measurementId={measurementId} input={key} label={label} groups={groups} current={current} onChange={(to) => change({ adjust: adjusted(current, key, to) })} />
  const keep = useMutation({
    mutationFn: () => api.saveVehicleSetup({ signals: namesOf(current, groups), options: current.options, measurement_id: measurementId, offered: offeredNames(offered, groups) }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['learned'] })
      queryClient.removeQueries({ predicate: ({ queryKey }) => queryKey[0] === 'vehicle-setup' && queryKey[1] !== measurementId }) // they can have these signals too
      const [car, around] = [partOf(current, groups, false), partOf(current, groups, true)]
      queryClient.setQueryData<Setup>(['vehicle-setup', measurementId], { known: true, signals: { ...car.signals, ...around.signals }, adjust: { ...car.adjust, ...around.adjust }, options: current.options })
      close()
    },
  })
  const suggest = useMutation({
    mutationFn: () => api.vehicleSetup(measurementId, true),
    onMutate: () => asked.current,
    onSuccess: (found, _, question) => {
      if (question !== asked.current) return // closed, or another file is shown now
      setByAi(null)
      const draft = withSuggestion(current, found)
      const added = Object.fromEntries(Object.entries(draft.signals).filter(([key, id]) => current.signals[key] !== id))
      useVehicle.setState({ draft, offered: { ...offered, ...offeredBy(added, found.learned) }, problems: [], editing: true, path: null })
    },
  })
  const hasAi = useAi()
  const ai = useMutation({
    mutationFn: (question: number) => askInputs(measurementId, current.signals, (found) => {
      if (question !== asked.current) return
      setByAi(found)
      // The user can go on choosing in the meantime.
      if (found.found.length) useVehicle.setState((s) => {
        const [before, draft] = [s.draft ?? current, withInputs(s.draft ?? current, found)]
        const added = Object.entries(found.signals).filter(([key]) => !before.signals[key]).map(([key, id]) => [key, { id, by: 'ai' as const }])
        return { draft, offered: { ...(s.offered ?? firstOffered(setup)), ...Object.fromEntries(added) }, editing: true, path: null }
      })
    }),
    onMutate: () => setByAi(null),
  })
  const sensors = sensorsOf(current)
  const remove = (sensor: string) => {
    const { [sensor]: _, ...rest } = current.options.sensors
    change({ ...without(current, (key) => isAround(key) && splitKey(key).sensor === sensor), options: { ...current.options, sensors: rest } })
  }
  const row = ({ role, label }: (typeof ROLES)[number]) => (
    <Row key={role} input={role} unit={current.adjust[role]?.unit} label={label} title={inputOf(role)} groups={groups} value={chosen.get(role) ?? null} note={adjustText(current.adjust[role])} edit={() => edit(role, label)}
      onPick={(s) => put((key) => key === role, { [role]: s.id })} onClear={() => put((key) => key === role, {})} />
  )
  const lamps = ROLES.filter(({ role }) => role in LAMP_OF)
  const instruments = ROLES.filter(({ role }) => DASHBOARD_ROLES.has(role))
  const wheels = hasWheels(chosen)
  const turns = [...chosen].some(([role, s]) => role.startsWith('wheel_') && /^(rpm|rps|1\/min|u\/min|min-1|r\/min|rev\/|rad\/s)/i.test(current.adjust[role]?.unit || s.unit))
  const failed = error ?? keep.error?.message ?? suggest.error?.message ?? ai.error?.message
  return (
    <AiRecording value={measurementId}>
    <Find value={find}>
    <Explained value={explained}>
    {/* React also tells a dialog when another one inside of it is closed. */}
    <dialog ref={box} className="vehicle-setup-box" role={large ? 'dialog' : 'group'} aria-label="Signals of the car" onClose={(e) => { if (e.target === e.currentTarget) setLarge(false) }} onClick={(e) => { if (large && e.target === e.currentTarget) setLarge(false) }}>
    <div className={`vehicle-setup${finding ? ' finding' : ''}`}>
      <div className="vehicle-find">
        {large && <h2>Signals of the car</h2>}
        <input type="search" aria-label="Find an input or a signal" placeholder="Find an input or a signal" value={text} onChange={(e) => setText(e.target.value)} />
        {/* One button for both, so that it has the focus again after the way back. */}
        <button type="button" className={large ? 'icon-button' : ''} aria-label={large ? 'Back to the picture' : undefined} title={large ? 'Back to the picture' : 'All inputs side by side, in several columns'} onClick={() => setLarge(!large)}>{large ? <Icon name="close" /> : 'Large window'}</button>
      </div>
      {!finding && <>
      <p className="muted small">
        {!sameSetup(current, setup) ? 'Changed, but not kept yet. Please check the picture, then keep them for this and other recordings.'
          : setup.known ? 'Kept for every recording that has signals with these names.'
          : known.length ? 'Suggested by what is known in this workspace, and by name and unit. Please check them, then keep them for this and other recordings.'
          : chosen.size ? 'Suggested by name and unit. Please check them, then keep them for this and other recordings.'
          : 'No signal was recognized by its name. Choose at least the speed, or two wheels of an axle.'}
      </p>
      <div className="vehicle-files">
        <button type="button" title="Fill all fields from a mapping file" onClick={() => chooseMapping(groups, current, setError)}>Load mapping</button>
        <button type="button" title="A table for Excel with all inputs, and the signals that are chosen here"
          onClick={() => download(new Blob([writeMapping(current, groups)], { type: 'text/csv' }), 'vehicle_mapping.csv')}>Save mapping</button>
        <button type="button" title="Look for the signals by their names again: of the own car, and of everything around it" disabled={suggest.isPending} onClick={() => suggest.mutate()}>Suggest</button>
        {hasAi && <button type="button" title="Let the AI look for signals for the inputs that have none. The names, messages, units, comments and states of the signals are sent to the AI of this server, but no samples"
          disabled={ai.isPending} onClick={() => ai.mutate(++asked.current)}>Ask the AI</button>}
      </div>
      {hasAi && <AiWhere disabled={ai.isPending} />}
      </>}
      {!finding && known.length > 0 && (
        <div className="mapping-problems ai-found" role="status">
          <b>Confirmed before in this workspace</b>
          <ul>{known.map((x) => <li key={x.input}>{labelOf(x.input)}: {x.people === 1 ? '1 person' : `${x.people} people`}</li>)}</ul>
        </div>
      )}
      {ai.isPending && <AiWaiting>{byAi ? 'Step 2 of 2: the AI looks for what is around the car' : 'Step 1 of 2: the AI looks for the signals of the car. This can take a minute'}</AiWaiting>}
      {byAi && (byAi.found.length > 0 || ai.isSuccess) && (
        <div className="mapping-problems ai-found" role="status">
          {(byAi.found.length > 0 || byAi.of > 0) && <b>{byAi.found.length ? 'The AI has added these signals. It can be wrong, so please check each one' : 'The AI has found no more signals'}</b>}
          <ul>{byAi.found.map((x) => <li key={x.input}>{labelOf(x.input)} is {signalOf(x)}</li>)}</ul>
          {missedOf(byAi) && <p className="muted small">{missedOf(byAi)}</p>}
        </div>
      )}
      {failed && <Notice tone="error" onClose={() => { setError(null); for (const x of [keep, suggest, ai]) if (x.error) x.reset() }}>{failed}</Notice>}
      {problems.length > 0 && (
        <div className="mapping-problems">
          <b>{problems.length === 1 ? 'One line of the mapping was not used' : `${problems.length} lines of the mapping were not used`}</b>
          <ul>{problems.slice(0, 100).map((x) => <li key={x}>{x}</li>)}</ul>
        </div>
      )}
      {!finding && <p className="muted small">Click the name of an input, such as <b>Speed</b>: it says what it is, which unit it needs, and how to find the right signal.</p>}
      <p className="vehicle-nothing muted">No input and no chosen signal has this name.</p>
      <div className="vehicle-inputs">{ROLES.filter(({ role }) => !(role in LAMP_OF) && !DASHBOARD_ROLES.has(role)).map(row)}</div>
      <Fold title="Lamps of the car" note={String(lamps.filter(({ role }) => chosen.has(role)).length || 'none')}>{lamps.map(row)}</Fold>
      <Fold title="Dashboard" note={String(instruments.filter(({ role }) => chosen.has(role)).length || 'none')}>{instruments.map(row)}</Fold>
      <div className="vehicle-inputs">
      {wheels && chosen.has('speed') && <Choice label="Speed from" value={current.options.speed_signal} no="the wheels" yes="the speed signal" onChange={(speed_signal) => option({ speed_signal })} />}
      {wheels && <NumberField label="Track width" title="From the middle of the left wheel to the middle of the right wheel. In a curve they do not turn equally fast." value={current.options.track} min={0.5} max={3} unit="m" onChange={(track) => option({ track })} />}
      {turns && <NumberField label="Wheel radius" title="From the middle of the wheel to the road. Needed because these signals are turns, not speeds." value={current.options.wheel_radius} min={0.1} max={1} unit="m" onChange={(wheel_radius) => option({ wheel_radius })} />}
      {chosen.has('yaw_rate') && <Side label="Positive yaw rate" right={current.options.yaw_right} onChange={(yaw_right) => option({ yaw_right })} />}
      {chosen.has('acceleration_y') && <Side label="Positive to the side" right={current.options.acceleration_right} onChange={(acceleration_right) => option({ acceleration_right })} />}
      {chosen.has('steering') && (
        <>
          <Side label="Positive steering" right={current.options.steering_right} onChange={(steering_right) => option({ steering_right })} />
          <NumberField label="Steering ratio" title="How far the steering wheel turns for 1° at the front wheels. Often 13 to 18, and 1 if the signal is the angle of the front wheels."
            value={current.options.ratio} min={0.5} max={50} unit=": 1" onChange={(ratio) => option({ ratio })} />
        </>
      )}
      {(wheels || chosen.has('steering')) && <NumberField label="Wheelbase" title="From the front axle to the rear axle" value={current.options.wheelbase} min={0.5} max={15} unit="m" onChange={(wheelbase) => option({ wheelbase })} />}
      </div>
      <Functions sensor="" groups={groups} current={current} put={put} option={option} edit={edit} />
      {(!sensors.length || sensors.includes('')) && (
        <Around sensor="" groups={groups} current={current} put={put} option={option} edit={edit} />
      )}
      {sensors.filter(Boolean).map((sensor) => <Sensor key={sensor} sensor={sensor} groups={groups} current={current} put={put} option={option} edit={edit} onRemove={() => remove(sensor)} />)}
      {!finding && <NewSensor taken={sensors} onAdd={(name) => option({ sensors: { ...current.options.sensors, [name]: { ...newSensor(name) } } })} />}
      {!finding && space && (
        <div className="muted small">
          {canEdit(space) && <>What you keep is also suggested to everyone in “{space.name}”. </>}
          <button type="button" className="link small" onClick={() => setListing(true)}>Learned signals</button>
          <LearnedDialog space={space} open={listing} onClose={() => setListing(false)} />
        </div>
      )}
      <div className="vehicle-buttons">
        {large && <button type="button" title="Back to the picture. What you have changed here stays, and is not kept yet" onClick={() => setLarge(false)}>Check the picture</button>}
        {(setup.known || !sameSetup(current, setup)) && <button type="button" onClick={close}>Cancel</button>}
        <button type="button" className="primary" disabled={!canMove(chosen) || keep.isPending} onClick={() => keep.mutate()}>Keep these signals</button>
      </div>
    </div>
    </dialog>
    </Explained>
    </Find>
    </AiRecording>
  )
}

interface PartProps { sensor: string; groups: Group[]; current: Draft; put: (gone: (key: string) => boolean, signals: Record<string, string>) => void; option: (options: Partial<VehicleOptions>) => void; edit: (key: string, label: string) => ReactNode }

/** One of several sensors: where it is, and what it sees. */
function Sensor({ onRemove, ...props }: PartProps & { onRemove: () => void }) {
  const { sensor, current, option } = props
  const own = optionsOf(current.options, sensor)
  const set = sensorOption(props)
  return (
    <section className="vehicle-sensor" aria-label={sensor}>
      <header><b>{sensor}</b><IconButton icon="close" label={`Remove ${sensor}`} onClick={onRemove} /></header>
      <Within title={sensor}>
      <Fold title="Place on the car" note={`${own.x} m, ${own.y} m, ${own.z} m, ${own.yaw}°`}>
        <NumberField label="Ahead" title="From the middle of the rear axle. 3.65 is the front bumper of a usual car." value={own.x} min={-20} max={20} unit="m ahead of the rear axle" onChange={(x) => set({ x })} />
        <NumberField label="To the left" title="From the middle of the car. Less than 0 is on the right." value={own.y} min={-5} max={5} unit="m" onChange={(y) => set({ y })} />
        <NumberField label="Up" title="From the middle of the rear axle, which is about 0.3 m above the road. Only needed for heights above the sensor." value={own.z} min={-1} max={5} unit="m above the rear axle" onChange={(z) => set({ z })} />
        <NumberField label="Looks to" title="0 is ahead, 90 to the left, -90 to the right, 180 behind. 0 too, if the sensor sends its values in the directions of the car." value={own.yaw} min={-180} max={180} unit="° to the left" onChange={(yaw) => set({ yaw })} />
      </Fold>
      <Around {...props} option={option} />
      </Within>
    </section>
  )
}

function NewSensor({ taken, onAdd }: { taken: string[]; onAdd: (name: string) => void }) {
  const [name, setName] = useState('')
  const id = name.trim().toLowerCase().replace(/[\s-]+/g, '_')
  const good = isSensorName(id) && !taken.includes(id) && taken.length < MOST_SENSORS
  return (
    <form className="vehicle-role" title="For several radars and cameras. Each one has its own place on the car and its own signals. A name such as rear_left_radar starts at the usual place of such a sensor. Please check it." onSubmit={(e) => { e.preventDefault(); if (good) { onAdd(id); setName('') } }}>
      <span>New sensor</span>
      <input className="sensor-name" value={name} maxLength={32} placeholder="front_radar" aria-label="Name of the new sensor" aria-invalid={!!name && !good} onChange={(e) => setName(e.target.value)} />
      <button type="submit" disabled={!good}>Add</button>
    </form>
  )
}

/** Changes how this sensor measures. */
const sensorOption = ({ sensor, current: { options }, option }: PartProps) => (change: Partial<SensorOptions>) =>
  option(sensor ? { sensors: { ...options.sensors, [sensor]: { ...optionsOf(options, sensor), ...change } } } : change)

/** What the car does by itself, and of what it warns. It belongs to no sensor. */
function Functions(props: PartProps) {
  const used = FUNCTION_NAMES.filter((n) => chosenOf(props, 'function', n).length)
  return (
    <Fold title={KINDS.function.title} note={used.map((n) => FUNCTIONS[n].short).join(', ') || 'none'}>
      <p className="muted small">The most important signals of each function are its state and its warning.</p>
      <div className="vehicle-parts">
        {FUNCTION_NAMES.map((n) => <Fold key={n} title={FUNCTIONS[n].short} hint={FUNCTIONS[n].title} note={countText(props, 'function', n)}><Values {...props} kind="function" n={n} /></Fold>)}
      </div>
    </Fold>
  )
}

/** Everything that this sensor can tell. */
const Around = (props: PartProps) => (
  <>
    <Objects {...props} />
    <Lines {...props} />
    <Things {...props} kind="sign" example="Sign1_DistX" />
    <Things {...props} kind="light" example="TrafficLight1_Color" />
    <Things {...props} kind="point" example="FreeSpace1_X"><Values {...props} kind="space" /></Things>
    {(['limit', 'road', 'health'] as const).map((kind) => (
      <Fold key={kind} title={KINDS[kind].title} note={countText(props, kind)}><Values {...props} kind={kind} /></Fold>
    ))}
  </>
)

/** Its content is only made when it is open. A recording can have several sensors with a hundred inputs each. While the user looks for something, all are open, and those without a hit are hidden. */
function Fold({ title, hint, note, children }: { title: string; hint?: string; note?: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const { finding } = useFind()
  return (
    <details open={open || finding} onToggle={(e) => { if (e.target === e.currentTarget && !finding) setOpen(e.currentTarget.open) }}>
      <summary title={hint}>{title} {note && <span className="muted">{note}</span>}</summary>
      {(open || finding) && <Within title={`${title} ${hint ?? ''}`}><div className="vehicle-inputs">{children}</div></Within>}
    </details>
  )
}

const chosenOf = ({ current, sensor }: PartProps, kind: KindName, n = '') => Object.keys(valuesOf(kind, n)).filter((value) => (n ? current.signals[keyFor(kind, n, value, sensor)] : numbersOf(current.signals, kind, value, sensor).size))
const countText = (props: PartProps, kind: KindName, of = '') => { const n = chosenOf(props, kind, of).length; return n ? `${n} signals`.replace(/^1 signals/, '1 signal') : 'none' }

/** One row for each value of a thing. Those that the picture does not need are below “More”. */
function Values({ kind, n = '', ...props }: PartProps & { kind: KindName; n?: string }) {
  const { sensor, groups, current: { signals, adjust }, put, edit } = props
  const byId = signalsOf(groups)
  const numbered = kindOf(kind).how === 'numbered'
  const listed = isListed(signals, kind, sensor)
  const values = Object.entries(valuesOf(kind, n))
  const row = ([value, { label, text }]: (typeof values)[number]) => {
    const all = numbered ? numbersOf(signals, kind, value, sensor) : new Map([[n, signals[keyFor(kind, n, value, sensor)] ?? '']])
    const [first] = all
    const key = keyFor(kind, first?.[0] ?? n, value, sensor)
    // Of an object, a signal is chosen once for all of them.
    const mine = (x: string) => (numbered ? isAround(x) && splitKey(x).sensor === sensor && readKey(x).kind === kind && readKey(x).value === value : x === key)
    const pick = (s: SignalInfo) => put(mine, numbered ? Object.fromEntries([...others(byId.get(s.id)!, groups, listed)].map(([i, x]) => [keyFor(kind, i, value, sensor), x.signal.id])) : { [key]: s.id })
    const note = [all.size > 1 && `${all.size} of them`, first && adjustText(adjust[key])].filter(Boolean).join(', ')
    return (
      <Row key={key} input={key} unit={adjust[key]?.unit} label={label} title={`${text}\n${inputFor(kind, numbered && !listed ? '{n}' : n, value, sensor)}`} groups={groups} value={byId.get(first?.[1] ?? '')?.signal ?? null} note={note} edit={() => edit(key, label)} onPick={pick} onClear={() => put(mine, {})} />
    )
  }
  const more = values.filter(([, x]) => x.more)
  const [main, rest] = more.length < values.length ? [values.filter(([, x]) => !x.more), more] : [values, []]
  const used = rest.filter(([value]) => chosenOf(props, kind, n).includes(value)).length
  return <>{main.map(row)}{rest.length > 0 && <Fold title="More" note={used ? `${used} chosen` : ''}>{rest.map(row)}</Fold>}</>
}

/** One signal is chosen for one sign, light or point. Those of the others are found by their names. */
function Things({ kind, example, children, ...props }: PartProps & { kind: 'sign' | 'light' | 'point'; example: string; children?: ReactNode }) {
  const { current: { signals }, sensor } = props
  const count = Math.max(...Object.keys(valuesOf(kind)).map((value) => numbersOf(signals, kind, value, sensor).size))
  return (
    <Fold title={KINDS[kind].title} note={isListed(signals, kind, sensor) ? 'one message for all' : count ? `${count}${kind === 'point' ? ' points' : ''}` : 'none'}>
      <p className="muted small">Choose the signals of the first one, for example {example}. The others are found by their names. Sides and places are those of the other road users.</p>
      <Values {...props} kind={kind} />
      {children}
    </Fold>
  )
}

/** One signal is chosen for one object. Those of the other objects are found by their names. */
function Objects(props: PartProps) {
  const { sensor, current, option } = props
  const own = optionsOf(current.options, sensor)
  const set = sensorOption(props)
  const { signals, options } = current
  const count = numbersOf(signals, 'object', 'distance_x', sensor).size
  return (
    <Fold title={KINDS.object.title} note={isListed(signals, 'object', sensor) ? 'one message for all' : String(count || 'none')}>
      <p className="muted small">Choose the signals of one object, for example Obj01_DistX. The other objects are found by their names.</p>
      <Values {...props} kind="object" />
      <Side label="Positive side" right={own.objects_right} onChange={(objects_right) => set({ objects_right })} />
      <Choice label="Speed" value={own.objects_ground} no="relative to the own car" yes="over ground" onChange={(objects_ground) => set({ objects_ground })} />
      <Choice label="Distance" value={own.objects_center} no="to the closest side" yes="to the center" onChange={(objects_center) => set({ objects_center })} />
      {!sensor && <NumberField label="Measured from" title="Where the distances start, in metres ahead of the rear axle. 3.65 is the front bumper of a usual car." value={options.objects_from} min={-10} max={20} unit="m ahead of the rear axle"
        onChange={(objects_from) => option({ objects_from })} />}
      {!sensor && (['object', 'sign', 'light'] as const).some((kind) => numbersOf(signals, kind, 'distance_z').size) && <NumberField label="Height of it" title="How high the sensor is above the middle of the rear axle, which is about 0.3 m above the road" value={options.objects_from_z} min={-1} max={5} unit="m above the rear axle"
        onChange={(objects_from_z) => option({ objects_from_z })} />}
    </Fold>
  )
}

function Lines(props: PartProps) {
  const { sensor, current, option } = props
  const own = optionsOf(current.options, sensor)
  const set = sensorOption(props)
  const [side, setSide] = useState<LineSide>('left')
  const { finding } = useFind()
  const { signals, options } = current
  const count = (Object.keys(SIDES) as LineSide[]).filter((x) => signals[keyFor('lane', x, 'offset', sensor)] || signals[keyFor('lane', x, 'c0', sensor)]).length
  return (
    <Fold title={KINDS.lane.title} note={String(count || 'none')}>
      {finding ? (Object.keys(SIDES) as LineSide[]).map((x) => <Fold key={x} title={SIDES[x]}><Values {...props} kind="lane" n={x} /></Fold>) : (
        <>
          <label className="vehicle-role">
            <span>Line</span>
            <select value={side} onChange={(e) => setSide(e.target.value as LineSide)}>{Object.entries(SIDES).map(([x, label]) => <option key={x} value={x}>{label}</option>)}</select>
          </label>
          <Values {...props} kind="lane" n={side} />
        </>
      )}
      <Side label="Positive side" right={own.lanes_right} onChange={(lanes_right) => set({ lanes_right })} />
      {!sensor && <NumberField label="Measured from" title="Where the lines are measured from, in metres ahead of the rear axle" value={options.lanes_from} min={-10} max={20} unit="m ahead of the rear axle" onChange={(lanes_from) => option({ lanes_from })} />}
    </Fold>
  )
}

/** What somebody has to know to choose the right signal. */
function About({ input, file, value, id, onClose }: { input: string; file: string; value: SignalInfo | null; id: string; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  // In the large window it lies above the next rows. In the panel, the name stays visible, too.
  useEffect(() => {
    const [mine, row, dialog] = [box.current!, box.current!.parentElement!, box.current!.closest('dialog')!]
    const above = dialog.matches(':modal')
    ;(above ? mine : row).scrollIntoView({ block: 'nearest' })
    if (!above) return
    // It can cover the next name, so a click anywhere else closes it. In its own row, a signal can be chosen meanwhile.
    const stop = new AbortController()
    document.addEventListener('pointerdown', (e) => { if (!row.contains(e.target as Node)) onClose() }, { signal: stop.signal })
    dialog.addEventListener('cancel', (e) => { if (e.target === dialog) { e.preventDefault(); onClose() } }, { signal: stop.signal }) // Esc
    return () => stop.abort()
  }, [])
  const { what, units, use, right, wrong, names } = guideOf(input)
  const rows = [['What it is', what], ['Unit', units], ['Used for', use], ['How to recognize it', right], ['Do not confuse with', wrong], ['Often called', names]] as const
  return (
    <div ref={box} className="input-guide" id={id}>
      <dl>
        {rows.map(([name, text]) => text && <div key={name}><dt>{name}</dt><dd>{text.split('**').map((x, i) => (i % 2 ? <b key={i}>{x}</b> : x))}</dd></div>)}
        {value && <div><dt>Your signal</dt><dd>{value.name}{value.unit && `, in ${value.unit}`}{value.comment && <>. The file says: “{value.comment}”</>}</dd></div>}
        <div><dt>In a mapping</dt><dd><code>{file}</code></dd></div>
      </dl>
    </div>
  )
}

function Row({ input, unit, label, title, groups, value, note, edit, onPick, onClear }: { input: string; unit?: string; label: string; title?: string; groups: Group[]; value: SignalInfo | null; note?: string; edit: () => ReactNode; onPick: (signal: SignalInfo) => void; onClear: () => void }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const [explained, explain] = useContext(Explained)
  const told = explained === id
  const guide = useMemo(() => guideOf(input), [input])
  if (!useFind().fits(label, title, guide.names, value?.name)) return null
  const problem = value && unitProblem(input, unit?.trim() || value.unit)
  return (
    <div className="vehicle-input">
      <div className="vehicle-role">
        <span><button type="button" className="input-name" aria-expanded={told} aria-controls={told ? id : undefined} title={`${guide.what.replaceAll('**', '')}\nClick for the unit, and how to find the right signal`} onClick={() => explain(told ? null : id)}>{label}</button>{guide.unit && <span className="muted"> {guide.unit}</span>}</span>
        <SignalPicker groups={groups} value={value} onPick={onPick} />
        <IconButton icon="edit" label={`What the numbers of ${label} mean`} aria-expanded={open && !!value} disabled={!value} onClick={() => setOpen(!open)} />
        <IconButton icon="close" label={`No signal for ${label}`} disabled={!value} onClick={onClear} />
        {(problem || (value && note)) && <small className={problem ? 'error-text' : 'muted'}>{[problem, note].filter(Boolean).join(' ')}</small>}
      </div>
      {told && <About id={id} input={input} file={title!.split('\n').at(-1)!} value={value} onClose={() => explain(null)} />}
      {open && value && edit()}
    </div>
  )
}

const Choice = ({ label, value, no, yes, onChange }: { label: string; value: boolean; no: string; yes: string; onChange: (value: boolean) => void }) => useFind().fits(label) && (
  <label className="vehicle-role">
    <span>{label}</span>
    <select value={value ? 'yes' : 'no'} onChange={(e) => onChange(e.target.value === 'yes')}><option value="no">{no}</option><option value="yes">{yes}</option></select>
  </label>
)
const Side = ({ label, right, onChange }: { label: string; right: boolean; onChange: (right: boolean) => void }) => <Choice label={label} value={right} no="is to the left" yes="is to the right" onChange={onChange} />

function NumberField({ label, title, value, min, max, unit, onChange }: { label: string; title: string; value: number; min: number; max: number; unit: string; onChange: (value: number) => void }) {
  const [text, setText] = useState<string | null>(null) // null: not being typed
  const { fits } = useFind()
  const read = (typed: string) => { const n = Number(typed.trim().replace(',', '.')); return typed.trim() && n >= min && n <= max ? n : null }
  if (!fits(label)) return null
  return (
    <label className="vehicle-role" title={title}>
      <span>{label}</span>
      <input inputMode="decimal" value={text ?? String(value)} aria-invalid={text !== null && read(text) === null} onBlur={() => setText(null)}
        onChange={(e) => { setText(e.target.value); const n = read(e.target.value); if (n !== null) onChange(n) }} />
      <span className="muted">{unit}</span>
    </label>
  )
}
