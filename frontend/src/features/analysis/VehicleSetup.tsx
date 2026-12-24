import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Group, SensorOptions, SignalInfo, VehicleOptions, VehicleSetup as Setup } from '../../api/types'
import { download } from '../../shared/download'
import { IconButton, Notice } from '../../shared/ui'
import { signalsOf } from '../workspace/compare'
import { SignalPicker } from './SignalPicker'
import { adjustText, canMove, chosenSignals, type Draft, hasWheels, namesOf, partOf, ROLES, sameSetup, useVehicle } from './vehicle'
import {
  inputOf, isAround, isSensorName, laneInput, laneKey, LINE, LINES, type LineValue, MOST_SENSORS, NEW_SENSOR, OBJECT, objectInput, objectKey, type ObjectValue, ofObjects, optionsOf, others, readMapping, sensorsOf,
  type Side as LineSide, splitKey, without, writeMapping,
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
      useVehicle.setState({ draft, problems, editing: true, path: null, camera: null })
      onError(null)
    } catch (e) { onError((e as Error).message) }
  }
  input.click()
}

/** Which signal is the speed, which one the brake, and which ones are around the car. */
export function VehicleSetup({ measurementId, groups, setup, current }: { measurementId: string; groups: Group[]; setup: Setup; current: Draft }) {
  const chosen = chosenSignals(current.signals, groups)
  const problems = useVehicle((s) => s.problems)
  const [error, setError] = useState<string | null>(null)
  const change = (draft: Partial<Draft>) => useVehicle.setState({ draft: { ...current, ...draft }, editing: true, ...(draft.signals && { path: null }) })
  const option = (options: Partial<VehicleOptions>) => change({ options: { ...current.options, ...options } })
  const close = () => useVehicle.setState({ draft: null, editing: false, problems: [] })
  /** Another signal for these inputs. What a mapping changed at the old one does not count for it. */
  const put = (gone: (key: string) => boolean, signals: Record<string, string>) => { const rest = without(current, gone); change({ ...rest, signals: { ...rest.signals, ...signals } }) }
  const keep = useMutation({
    mutationFn: () => api.saveVehicleSetup({ signals: namesOf(current, groups), options: current.options }),
    onSuccess: () => {
      queryClient.removeQueries({ predicate: ({ queryKey }) => queryKey[0] === 'vehicle-setup' && queryKey[1] !== measurementId }) // they can have these signals too
      const [car, around] = [partOf(current, groups, false), partOf(current, groups, true)]
      queryClient.setQueryData<Setup>(['vehicle-setup', measurementId], { known: true, signals: { ...car.signals, ...around.signals }, adjust: { ...car.adjust, ...around.adjust }, options: current.options })
      close()
    },
  })
  const suggest = useMutation({
    mutationFn: () => api.vehicleSetup(measurementId, true),
    onSuccess: (found) => {
      // Nobody can guess the sensors with names. They stay as they are, without a second one from the suggestion.
      const named = sensorsOf(current).some(Boolean)
      const [mine, theirs] = [without(current, (key) => !named || !isAround(key)), without({ ...current, ...found }, (key) => named && isAround(key))]
      useVehicle.setState({ draft: { signals: { ...theirs.signals, ...mine.signals }, adjust: { ...theirs.adjust, ...mine.adjust }, options: current.options }, problems: [], editing: true, path: null })
    },
  })
  const sensors = sensorsOf(current)
  const remove = (sensor: string) => {
    const { [sensor]: _, ...rest } = current.options.sensors
    change({ ...without(current, (key) => isAround(key) && splitKey(key).sensor === sensor), options: { ...current.options, sensors: rest } })
  }
  const wheels = hasWheels(chosen)
  const turns = [...chosen].some(([role, s]) => role.startsWith('wheel_') && /^(rpm|rps|1\/min|u\/min|min-1|r\/min|rev\/|rad\/s)/i.test(current.adjust[role]?.unit || s.unit))
  const failed = error ?? keep.error?.message ?? suggest.error?.message
  return (
    <div className="vehicle-setup">
      <p className="muted small">
        {!sameSetup(current, setup) ? 'Changed, but not kept yet. Please check the picture, then keep them for this and other recordings.'
          : setup.known ? 'Kept for every recording that has signals with these names.'
          : chosen.size ? 'Suggested by name and unit. Please check them, then keep them for this and other recordings.'
          : 'No signal was recognized by its name. Choose at least the speed, or two wheels of an axle.'}
      </p>
      <div className="vehicle-files">
        <button type="button" title="Fill all fields from a mapping file" onClick={() => chooseMapping(groups, current, setError)}>Load mapping</button>
        <button type="button" title="A table for Excel with all inputs, and the signals that are chosen here"
          onClick={() => download(new Blob([writeMapping(current, groups)], { type: 'text/csv' }), 'vehicle_mapping.csv')}>Save mapping</button>
        <button type="button" title="Look for the signals by their names again" disabled={suggest.isPending} onClick={() => suggest.mutate()}>Suggest</button>
      </div>
      {failed && <Notice tone="error">{failed}</Notice>}
      {problems.length > 0 && (
        <div className="mapping-problems">
          <b>{problems.length === 1 ? 'One line of the mapping was not used' : `${problems.length} lines of the mapping were not used`}</b>
          <ul>{problems.slice(0, 100).map((x) => <li key={x}>{x}</li>)}</ul>
        </div>
      )}
      {ROLES.map(({ role, label }) => (
        <Row key={role} label={label} title={inputOf(role)} groups={groups} value={chosen.get(role) ?? null} note={adjustText(current.adjust[role])}
          onPick={(s) => put((key) => key === role, { [role]: s.id })} onClear={() => put((key) => key === role, {})} />
      ))}
      {wheels && chosen.has('speed') && <Choice label="Speed from" value={current.options.speed_signal} no="the wheels" yes="the speed signal" onChange={(speed_signal) => option({ speed_signal })} />}
      {wheels && <NumberField label="Track width" title="From the middle of the left wheel to the middle of the right wheel. In a curve they do not turn equally fast." value={current.options.track} min={0.5} max={3} unit="m" onChange={(track) => option({ track })} />}
      {turns && <NumberField label="Wheel radius" title="From the middle of the wheel to the road. Needed because these signals are turns, not speeds." value={current.options.wheel_radius} min={0.1} max={1} unit="m" onChange={(wheel_radius) => option({ wheel_radius })} />}
      {chosen.has('yaw_rate') && <Side label="Positive yaw rate" right={current.options.yaw_right} onChange={(yaw_right) => option({ yaw_right })} />}
      {chosen.has('steering') && (
        <>
          <Side label="Positive steering" right={current.options.steering_right} onChange={(steering_right) => option({ steering_right })} />
          <NumberField label="Steering ratio" title="How far the steering wheel turns for 1° at the front wheels. Often 13 to 18, and 1 if the signal is the angle of the front wheels."
            value={current.options.ratio} min={0.5} max={50} unit=": 1" onChange={(ratio) => option({ ratio })} />
        </>
      )}
      {(wheels || chosen.has('steering')) && <NumberField label="Wheelbase" title="From the front axle to the rear axle" value={current.options.wheelbase} min={0.5} max={15} unit="m" onChange={(wheelbase) => option({ wheelbase })} />}
      {(!sensors.length || sensors.includes('')) && (
        <>
          <Objects sensor="" groups={groups} current={current} put={put} option={option} />
          <Lines sensor="" groups={groups} current={current} put={put} option={option} />
        </>
      )}
      {sensors.filter(Boolean).map((sensor) => <Sensor key={sensor} sensor={sensor} groups={groups} current={current} put={put} option={option} onRemove={() => remove(sensor)} />)}
      <NewSensor taken={sensors} onAdd={(name) => option({ sensors: { ...current.options.sensors, [name]: { ...NEW_SENSOR } } })} />
      <div className="vehicle-buttons">
        {(setup.known || !sameSetup(current, setup)) && <button type="button" onClick={close}>Cancel</button>}
        <button type="button" className="primary" disabled={!canMove(chosen) || keep.isPending} onClick={() => keep.mutate()}>Keep these signals</button>
      </div>
    </div>
  )
}

interface PartProps { sensor: string; groups: Group[]; current: Draft; put: (gone: (key: string) => boolean, signals: Record<string, string>) => void; option: (options: Partial<VehicleOptions>) => void }

/** One of several sensors: where it is, and what it sees. */
function Sensor({ onRemove, ...props }: PartProps & { onRemove: () => void }) {
  const { sensor, current, option } = props
  const own = optionsOf(current.options, sensor)
  const set = sensorOption(props)
  return (
    <section className="vehicle-sensor" aria-label={sensor}>
      <header><b>{sensor}</b><IconButton icon="close" label={`Remove ${sensor}`} onClick={onRemove} /></header>
      <details>
        <summary>Place on the car <span className="muted">{own.x} m, {own.y} m, {own.z} m, {own.yaw}°</span></summary>
        <NumberField label="Ahead" title="From the middle of the rear axle. 3.65 is the front bumper of a usual car." value={own.x} min={-20} max={20} unit="m ahead of the rear axle" onChange={(x) => set({ x })} />
        <NumberField label="To the left" title="From the middle of the car. Less than 0 is on the right." value={own.y} min={-5} max={5} unit="m" onChange={(y) => set({ y })} />
        <NumberField label="Up" title="From the middle of the rear axle, which is about 0.3 m above the road. Only needed for heights above the sensor." value={own.z} min={-1} max={5} unit="m above the rear axle" onChange={(z) => set({ z })} />
        <NumberField label="Looks to" title="0 is ahead, 90 to the left, -90 to the right, 180 behind. 0 too, if the sensor sends its values in the directions of the car." value={own.yaw} min={-180} max={180} unit="° to the left" onChange={(yaw) => set({ yaw })} />
      </details>
      <Objects {...props} option={option} />
      <Lines {...props} option={option} />
    </section>
  )
}

function NewSensor({ taken, onAdd }: { taken: string[]; onAdd: (name: string) => void }) {
  const [name, setName] = useState('')
  const id = name.trim().toLowerCase().replace(/[\s-]+/g, '_')
  const good = isSensorName(id) && !taken.includes(id) && taken.length < MOST_SENSORS
  return (
    <form className="vehicle-role" title="For several radars and cameras. Each one has its own place on the car and its own signals." onSubmit={(e) => { e.preventDefault(); if (good) { onAdd(id); setName('') } }}>
      <span>New sensor</span>
      <input className="sensor-name" value={name} maxLength={32} placeholder="front_radar" aria-label="Name of the new sensor" aria-invalid={!!name && !good} onChange={(e) => setName(e.target.value)} />
      <button type="submit" disabled={!good}>Add</button>
    </form>
  )
}

/** Changes how this sensor measures. */
const sensorOption = ({ sensor, current: { options }, option }: PartProps) => (change: Partial<SensorOptions>) =>
  option(sensor ? { sensors: { ...options.sensors, [sensor]: { ...optionsOf(options, sensor), ...change } } } : change)

/** One signal is chosen for one object. Those of the other objects are found by their names. */
function Objects(props: PartProps) {
  const { sensor, groups, current, put, option } = props
  const own = optionsOf(current.options, sensor)
  const set = sensorOption(props)
  const byId = signalsOf(groups)
  const { signals, adjust, options } = current
  const count = ofObjects(signals, 'distance_x', sensor).size
  const listed = (Object.keys(OBJECT) as ObjectValue[]).some((x) => ofObjects(signals, x, sensor).has(''))
  return (
    <details>
      <summary>Other road users <span className="muted">{listed ? 'one message for all' : count || 'none'}</span></summary>
      <p className="muted small">Choose the signals of one object, for example Obj01_DistX. The other objects are found by their names.</p>
      {(Object.keys(OBJECT) as ObjectValue[]).map((value) => {
        const all = ofObjects(signals, value, sensor)
        const [first] = all
        const mine = (key: string) => splitKey(key).sensor === sensor && splitKey(key).rest.startsWith('object.') && key.endsWith(`.${value}`)
        const note = [all.size > 1 && `${all.size} objects`, first && adjustText(adjust[objectKey(first[0], value, sensor)])].filter(Boolean).join(', ')
        return (
          <Row key={value} label={OBJECT[value].label} title={`${OBJECT[value].text}\n${objectInput('{n}', value, sensor)}`} groups={groups} value={byId.get(first?.[1] ?? '')?.signal ?? null} note={note}
            onPick={(s) => put(mine, Object.fromEntries([...others(byId.get(s.id)!, groups, listed)].map(([n, x]) => [objectKey(n, value, sensor), x.signal.id])))} onClear={() => put(mine, {})} />
        )
      })}
      <Side label="Positive side" right={own.objects_right} onChange={(objects_right) => set({ objects_right })} />
      <Choice label="Speed" value={own.objects_ground} no="relative to the own car" yes="over ground" onChange={(objects_ground) => set({ objects_ground })} />
      <Choice label="Distance" value={own.objects_center} no="to the closest side" yes="to the center" onChange={(objects_center) => set({ objects_center })} />
      {!sensor && <NumberField label="Measured from" title="Where the distances start, in metres ahead of the rear axle. 3.65 is the front bumper of a usual car." value={options.objects_from} min={-10} max={20} unit="m ahead of the rear axle"
        onChange={(objects_from) => option({ objects_from })} />}
      {!sensor && ofObjects(signals, 'distance_z').size > 0 && <NumberField label="Height of it" title="How high the sensor is above the middle of the rear axle, which is about 0.3 m above the road" value={options.objects_from_z} min={-1} max={5} unit="m above the rear axle"
        onChange={(objects_from_z) => option({ objects_from_z })} />}
    </details>
  )
}

function Lines(props: PartProps) {
  const { sensor, groups, current, put, option } = props
  const own = optionsOf(current.options, sensor)
  const set = sensorOption(props)
  const [side, setSide] = useState<LineSide>('left')
  const byId = signalsOf(groups)
  const { signals, adjust, options } = current
  const count = (Object.keys(LINES) as LineSide[]).filter((x) => signals[laneKey(x, 'offset', sensor)]).length
  return (
    <details>
      <summary>Lane lines <span className="muted">{count || 'none'}</span></summary>
      <label className="vehicle-role">
        <span>Line</span>
        <select value={side} onChange={(e) => setSide(e.target.value as LineSide)}>{Object.entries(LINES).map(([x, label]) => <option key={x} value={x}>{label}</option>)}</select>
      </label>
      {(Object.keys(LINE) as LineValue[]).map((value) => {
        const key = laneKey(side, value, sensor)
        return (
          <Row key={key} label={LINE[value].label} title={`${LINE[value].text}\n${laneInput(side, value, sensor)}`} groups={groups} value={byId.get(signals[key] ?? '')?.signal ?? null} note={adjustText(adjust[key])}
            onPick={(s) => put((x) => x === key, { [key]: s.id })} onClear={() => put((x) => x === key, {})} />
        )
      })}
      <Side label="Positive side" right={own.lanes_right} onChange={(lanes_right) => set({ lanes_right })} />
      {!sensor && <NumberField label="Measured from" title="Where the lines are measured from, in metres ahead of the rear axle" value={options.lanes_from} min={-10} max={20} unit="m ahead of the rear axle" onChange={(lanes_from) => option({ lanes_from })} />}
    </details>
  )
}

const Row = ({ label, title, groups, value, note, onPick, onClear }: { label: string; title?: string; groups: Group[]; value: SignalInfo | null; note?: string; onPick: (signal: SignalInfo) => void; onClear: () => void }) => (
  <div className="vehicle-role" title={title}>
    <span>{label}</span>
    <SignalPicker groups={groups} value={value} onPick={onPick} />
    <IconButton icon="close" label={`No signal for ${label}`} disabled={!value} onClick={onClear} />
    {value && note && <small className="muted">{note}</small>}
  </div>
)

const Choice = ({ label, value, no, yes, onChange }: { label: string; value: boolean; no: string; yes: string; onChange: (value: boolean) => void }) => (
  <label className="vehicle-role">
    <span>{label}</span>
    <select value={value ? 'yes' : 'no'} onChange={(e) => onChange(e.target.value === 'yes')}><option value="no">{no}</option><option value="yes">{yes}</option></select>
  </label>
)
const Side = ({ label, right, onChange }: { label: string; right: boolean; onChange: (right: boolean) => void }) => <Choice label={label} value={right} no="is to the left" yes="is to the right" onChange={onChange} />

function NumberField({ label, title, value, min, max, unit, onChange }: { label: string; title: string; value: number; min: number; max: number; unit: string; onChange: (value: number) => void }) {
  const [text, setText] = useState<string | null>(null) // null: not being typed
  const read = (typed: string) => { const n = Number(typed.trim().replace(',', '.')); return typed.trim() && n >= min && n <= max ? n : null }
  return (
    <label className="vehicle-role" title={title}>
      <span>{label}</span>
      <input inputMode="decimal" value={text ?? String(value)} aria-invalid={text !== null && read(text) === null} onBlur={() => setText(null)}
        onChange={(e) => { setText(e.target.value); const n = read(e.target.value); if (n !== null) onChange(n) }} />
      <span className="muted">{unit}</span>
    </label>
  )
}
