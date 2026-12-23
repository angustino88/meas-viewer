import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Group, VehicleOptions, VehicleSetup as Setup } from '../../api/types'
import { IconButton, Notice } from '../../shared/ui'
import { SignalPicker } from './SignalPicker'
import { canMove, chosenSignals, type Draft, namesOf, ROLES, sameSetup, useVehicle } from './vehicle'

/** Which signal is the speed, which one the brake, and so on. */
export function VehicleSetup({ measurementId, groups, setup, current }: { measurementId: string; groups: Group[]; setup: Setup; current: Draft }) {
  const chosen = chosenSignals(current.signals, groups)
  const change = (draft: Partial<Draft>) => useVehicle.setState({ draft: { ...current, ...draft }, editing: true, ...(draft.signals && { path: null }) })
  const option = (options: Partial<VehicleOptions>) => change({ options: { ...current.options, ...options } })
  const close = () => useVehicle.setState({ draft: null, editing: false })
  const keep = useMutation({
    mutationFn: () => api.saveVehicleSetup({ signals: namesOf(current.signals, groups), options: current.options }),
    onSuccess: () => {
      queryClient.removeQueries({ predicate: ({ queryKey }) => queryKey[0] === 'vehicle-setup' && queryKey[1] !== measurementId }) // they can have these signals too
      queryClient.setQueryData<Setup>(['vehicle-setup', measurementId], { known: true, signals: Object.fromEntries([...chosen].map(([role, s]) => [role, s.id])), options: current.options })
      close()
    },
  })
  return (
    <div className="vehicle-setup">
      <p className="muted small">
        {setup.known ? 'Kept for every recording that has signals with these names.'
          : chosen.size ? 'Suggested by name and unit. Please check them, then keep them for this and other recordings.'
          : 'No signal was recognized by its name. Choose at least the speed.'}
      </p>
      {ROLES.map(({ role, label }) => (
        <div key={role} className="vehicle-role">
          <span>{label}</span>
          <SignalPicker groups={groups} value={chosen.get(role) ?? null} onPick={(s) => change({ signals: { ...current.signals, [role]: s.id } })} />
          <IconButton icon="close" label={`No signal for ${label}`} disabled={!chosen.has(role)}
            onClick={() => { const { [role]: _, ...signals } = current.signals; change({ signals }) }} />
        </div>
      ))}
      {chosen.has('yaw_rate') && <Side label="Positive yaw rate" right={current.options.yaw_right} onChange={(yaw_right) => option({ yaw_right })} />}
      {chosen.has('steering') && (
        <>
          <Side label="Positive steering" right={current.options.steering_right} onChange={(steering_right) => option({ steering_right })} />
          <NumberField label="Steering ratio" title="How far the steering wheel turns for 1° at the front wheels. Often 13 to 18, and 1 if the signal is the angle of the front wheels."
            value={current.options.ratio} min={0.5} max={50} unit=": 1" onChange={(ratio) => option({ ratio })} />
          <NumberField label="Wheelbase" title="From the front axle to the rear axle" value={current.options.wheelbase} min={0.5} max={15} unit="m" onChange={(wheelbase) => option({ wheelbase })} />
        </>
      )}
      {keep.error && <Notice tone="error">{keep.error.message}</Notice>}
      <div className="vehicle-buttons">
        {(setup.known || !sameSetup(current, setup)) && <button type="button" onClick={close}>Cancel</button>}
        <button type="button" className="primary" disabled={!canMove(chosen) || keep.isPending} onClick={() => keep.mutate()}>Keep these signals</button>
      </div>
    </div>
  )
}

const Side = ({ label, right, onChange }: { label: string; right: boolean; onChange: (right: boolean) => void }) => (
  <label className="vehicle-role">
    <span>{label}</span>
    <select value={right ? 'right' : 'left'} onChange={(e) => onChange(e.target.value === 'right')}><option value="left">is to the left</option><option value="right">is to the right</option></select>
  </label>
)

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
