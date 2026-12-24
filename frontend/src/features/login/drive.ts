/** The drive on the start page: speeding up through the gears, and braking behind a truck. Calculated, so that all of its signals fit together. */

export const LENGTH = 54 // s
export const BRAKING = { start: 29, end: 37 }
const STEP = 0.1
const UP = [24, 45, 68, 90] // km/h at which the next gear follows
const DOWN = [16, 34, 52, 74] // and the one before
const RPM = [112, 62, 42, 31, 25] // for each km/h, by gear
const NEAREST = 12 // m to the truck at the end of the braking

export interface Moment { t: number; speed: number; rpm: number; gear: number; braking: boolean; way: number /* m */; gap: number /* m to the truck */ }

function calculate(): Moment[] {
  const list: Moment[] = []
  let [speed, gear, way, shifting] = [0, 1, 0, 0]
  for (let i = 0; i <= LENGTH / STEP; i++) {
    const t = i * STEP
    const braking = t >= BRAKING.start && t < BRAKING.end
    shifting = Math.max(shifting - STEP, 0)
    if (braking) speed -= 9 * STEP * Math.min((t - BRAKING.start) * 1.5, (BRAKING.end - t) * 1.2, 1.15)
    // Less and less, the faster it is. Nothing while the clutch is open.
    else if (t > 2 && !shifting) speed += (t < BRAKING.start ? 9.5 : 5) * STEP * Math.max(1 - speed / 103, 0) ** 0.6 * Math.min(t < BRAKING.start ? t - 2 : t - BRAKING.end, 1)
    if (gear < 5 && !braking && speed > UP[gear - 1]!) { gear++; shifting = 0.6 }
    if (gear > 1 && braking && speed < DOWN[gear - 2]!) gear--
    way += (speed / 3.6) * STEP
    list.push({ t, speed, rpm: Math.max(speed * RPM[gear - 1]!, 800), gear, braking, way, gap: NEAREST })
  }
  // The truck drives as fast as the car after the braking, and that is why it brakes.
  const at = Math.round(BRAKING.end / STEP)
  for (let i = at - 1; i >= 0; i--) list[i]!.gap = list[i + 1]!.gap + (Math.max(list[i]!.speed - list[at]!.speed, 0) / 3.6) * STEP
  return list
}

export const DRIVE = calculate()
export const momentAt = (t: number) => DRIVE[Math.min(Math.max(Math.round(t / STEP), 0), DRIVE.length - 1)]!

/** A curve as an SVG path. `steps`: a state, which keeps its value until the next one. */
export function curve(read: (m: Moment) => number, x: (t: number) => number, y: (value: number) => number, steps = false): string {
  let path = ''
  let last = NaN
  for (const m of DRIVE) {
    const value = read(m)
    if (steps && value === last && m !== DRIVE.at(-1)) continue
    const [px, py] = [x(m.t).toFixed(1), y(value).toFixed(1)]
    path += !path ? `M${px} ${py}` : steps ? `H${px}V${py}` : `L${px} ${py}`
    last = value
  }
  return path
}
