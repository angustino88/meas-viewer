import type { SurroundingsData } from '../../api/types'
import { type Fact, known, metres, reader, signed, type Told } from './told'
import { FUNCTION_NAMES, FUNCTIONS, type FunctionName } from './vehicleInputs'

/** strong: it brakes, or it warns as strongly as it can. quiet: nothing happens. */
export type Tone = 'strong' | 'warning' | 'active' | 'fault' | 'quiet'
/** What a function of the car does at one moment. */
export interface Does { key: FunctionName; short: string; title: string; status: string; tone: Tone; alerts: Alert[]; facts: Fact[] }
export type Where = 'front' | 'rear' | 'left' | 'right' | 'line_left' | 'line_right' | 'rear_left' | 'rear_right'
/** Where around the car it warns of something. */
export interface Alert { where: Where; strong: boolean }

/** To which part of the car the warnings of a function belong. Of parking sensors nobody says whether it is the front or the rear. */
const PLACE: Record<FunctionName, 'front' | 'rear' | '' | 'line_' | 'rear_' | null> = {
  acc: null, fcw: 'front', aeb: 'front', eba: 'front', aes: 'front', ldw: 'line_', lka: 'line_', bsw: '', lca: '', rcta: 'rear_', rcw: 'rear', rear_aeb: 'rear', dow: '', pdc: null,
}
const BRAKES: readonly FunctionName[] = ['aeb', 'eba', 'rear_aeb']
const STATES: Record<string, [string, Tone]> = {
  fault: ['Fault', 'fault'], override: ['Driver overrides', 'quiet'], active: ['Active', 'active'], 'not active': ['Not active', 'quiet'], standby: ['Standby', 'quiet'], unavailable: ['Not available', 'quiet'], off: ['Off', 'quiet'],
}
const WARNINGS = ['warning', 'warning_left', 'warning_right'] as const

function warningsOf(told: Told): { left: number; right: number; any: number; known: boolean } {
  const found = { left: 0, right: 0, any: 0, known: false }
  for (const name of WARNINGS) {
    const means = told.means(name)
    if (means) found.known = true
    if (!means || means === 'no warning') continue
    const level = means === 'strong warning' ? 2 : 1
    if (name !== 'warning_right' && (name === 'warning_left' || means === 'warning left')) found.left = Math.max(found.left, level)
    else if (name === 'warning_right' || means === 'warning right') found.right = Math.max(found.right, level)
    else found.any = level
  }
  return found
}

function doesNow(key: FunctionName, told: Told, sent: readonly string[]): Does | null {
  const { short, title } = FUNCTIONS[key]
  const [means, warns, active] = [told.means('state'), warningsOf(told), told.flag('active')]
  const brakes = BRAKES.includes(key)
  const facts = factsOf(key, told)
  const acts = means === 'active' || active === true
  const level = Math.max(warns.left, warns.right, warns.any)
  let [status, tone]: [string, Tone] = STATES[means] ?? [told.text('state') || (active === false ? 'Not active' : told.flag('enabled') === false ? 'Off' : warns.known ? 'No warning' : told.flag('enabled') ? 'Switched on' : ''), 'quiet']
  if (told.flag('failed') || means === 'fault') [status, tone] = STATES.fault!
  else if (told.flag('override') || means === 'override') [status, tone] = STATES.override!
  else if (brakes && acts) [status, tone] = ['Brakes', 'strong']
  else if (level) {
    const side = warns.any || (warns.left && warns.right) ? '' : warns.left ? ' left' : ' right'
    ;[status, tone] = [`Warning${side}`, level > 1 ? 'strong' : 'warning']
  } else if (acts) [status, tone] = STATES.active!
  if (!status && !facts.length) return null

  const [place, alerts] = [PLACE[key], [] as Alert[]]
  if (place !== null && tone !== 'fault') {
    // Its own signal says it best. Some cars only say that the function is active, which is the same for a warning.
    const lit = WARNINGS.some((x) => sent.includes(x)) ? level : acts && key !== 'lka' ? 1 : 0
    if (place === 'front' || place === 'rear') {
      if (lit || (brakes && acts)) alerts.push({ where: place, strong: lit > 1 || (brakes && acts) })
    } else for (const side of ['left', 'right'] as const) {
      const one = Math.max(warns[side], warns.left || warns.right ? 0 : lit)
      if (one) alerts.push({ where: `${place}${side}` as Where, strong: one > 1 })
    }
  }
  return { key, short, title, status, tone, alerts, facts }
}

const factsOf = (key: FunctionName, told: Told): Fact[] => {
  const measured = (value: string, write: (v: number) => string) => { const v = told.number(value); return v === null ? '' : write(v) }
  const yes = (value: string) => { const v = told.flag(value); return v === null ? '' : v ? 'yes' : 'no' }
  return known([
    ['State', told.text('state')], ['Warning', told.text('warning')], ['Warning left', told.text('warning_left')], ['Warning right', told.text('warning_right')],
    ['Set speed', measured('set_speed', (v) => `${Math.round(v * 3.6)} km/h`)], ['Set time gap', told.text('time_gap')], ['Distance to target', measured('distance', metres)],
    // Some cars send the braking as a positive number, others as a negative one.
    BRAKES.includes(key) ? ['Wanted braking', measured('acceleration', (v) => `${Math.abs(v).toFixed(1)} m/s²`)] : ['Wanted acceleration', measured('acceleration', (v) => `${signed(v)} m/s²`)],
    ['TTC', measured('ttc', (v) => `${v.toFixed(1)} s`)], ['Is active', yes('active')], ['Driver overrides', yes('override')], ['Switched on', yes('enabled')], ['Has a fault', yes('failed')],
  ])
}

/** What all functions of the car do, always in the same order, so that nothing jumps while it drives. */
export function functionsAt(data: SurroundingsData, t: number): Does[] {
  const at = reader(data, t)
  return FUNCTION_NAMES.flatMap((key) => {
    const values = data.functions[key]
    const does = values && doesNow(key, at(values), Object.keys(values))
    return does ? [does] : []
  })
}

/** One mark for each place around the car: the strongest one. */
export function alertsOf(functions: Does[]): Alert[] {
  const found = new Map<Where, boolean>()
  for (const { where, strong } of functions.flatMap((x) => x.alerts)) found.set(where, strong || (found.get(where) ?? false))
  return [...found].map(([where, strong]) => ({ where, strong }))
}

/** What is written into the picture: only what happens now. */
export const happens = (functions: Does[]) => functions.filter((x) => x.tone !== 'quiet')
export function chipText({ key, short, status, facts }: Does): string {
  const set = key === 'acc' && status === 'Active' && facts.find(([name]) => name === 'Set speed')?.[1]
  return `${short}: ${status.toLowerCase()}${set ? `, ${set}` : ''}`
}
