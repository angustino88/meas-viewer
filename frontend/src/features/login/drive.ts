/** The drive on the start page: a lap that begins again where it ends, with an emergency braking. Calculated, so that all of its signals fit together. */

export const LAP = 26 // s
export const BRAKING = { start: 20, end: 24.5 }
const ABS = { start: 20.7, end: 23.7 }
const STEP = 0.04
const UP = [24, 45, 68, 88] // km/h at which the next gear follows
const DOWN = [16, 34, 52, 74] // and the one before
const RPM = [112, 62, 42, 31, 25] // for each km/h, by gear

export interface Moment {
  way: number // m since the start of the lap
  speed: number // km/h
  wheel: number // km/h of one wheel
  rpm: number
  pressure: number // bar, of the brake
}

/** Noise that is the same every time. `inertia`: how much of the last value stays. */
function noise(seed: number, inertia: number) {
  let value = 0
  return (size: number) => {
    seed = (seed * 48271) % 2147483647
    value = value * inertia + (seed / 2147483647 - 0.5) * 2 * (1 - inertia)
    return (value * size) / Math.sqrt((1 - inertia) / (1 + inertia))
  }
}

function calculate(): { moments: Moment[]; length: number } {
  const [engine, tyre, valve] = [noise(11, 0.4), noise(31, 0.5), noise(59, 0.6)]
  let [speed, gear, way, shifting, rpm, push] = [28, 2, 0, 0, 1700, 0]
  let moments: Moment[] = []
  // The first laps only find the speed at which the end fits the start.
  for (let lap = 0; lap < 4; lap++) {
    moments = []
    way = 0
    for (let i = 0; i < Math.round(LAP / STEP); i++) {
      const t = i * STEP
      const braking = t >= BRAKING.start && t < BRAKING.end
      moments.push({ way, speed, rpm: rpm + engine(28), wheel: 0, pressure: 0 })
      shifting = Math.max(shifting - STEP, 0)
      if (braking) speed -= 21 * STEP * Math.min((t - BRAKING.start) * 2.2, (BRAKING.end - t) * 1.6, 1)
      // Less and less, the faster it is. Nothing while the clutch is open.
      else if (!shifting) speed += 13 * STEP * Math.max(1 - speed / 112, 0) ** 0.6 * Math.min((t - BRAKING.end + LAP) % LAP, 1)
      if (gear < 5 && !braking && speed > UP[gear - 1]!) { gear++; shifting = 0.5 }
      if (gear > 1 && braking && speed < DOWN[gear - 2]!) gear--
      way += (speed / 3.6) * STEP
      rpm += (Math.max(speed * RPM[gear - 1]!, 800) - rpm) * 0.45
      push += ((braking ? 92 * Math.min((BRAKING.end - t) * 1.6, 1) : 0) - push) * 0.18
      // The valves let the pressure go when the wheel is about to lock, about four times a second.
      const release = t >= ABS.start && t < ABS.end ? Math.max(Math.sin(t * 25), 0) ** 1.5 : 0
      Object.assign(moments.at(-1)!, { wheel: speed * (1 - 0.34 * release) + tyre(0.7), pressure: Math.max(push * (1 - 0.38 * release) + valve(1.2) * (push > 3 ? 1 : 0), 0) })
    }
  }
  return { moments, length: way }
}

export const { moments: DRIVE, length: LAP_LENGTH } = calculate()

/** `i` may be before or after the lap: the drive goes on in both directions. */
export function sampleAt(i: number): Moment {
  const lap = Math.floor(i / DRIVE.length)
  const m = DRIVE[i - lap * DRIVE.length]!
  return lap ? { ...m, way: m.way + lap * LAP_LENGTH } : m
}
export const indexAt = (t: number) => t / STEP
/** With the values between two samples, so that nothing jumps. */
export function momentAt(t: number): Moment {
  const i = Math.floor(indexAt(t))
  const part = indexAt(t) - i
  const [a, b] = [sampleAt(i), sampleAt(i + 1)]
  const mix = (key: keyof Moment) => a[key] + (b[key] - a[key]) * part
  return { way: mix('way'), speed: mix('speed'), wheel: mix('wheel'), rpm: mix('rpm'), pressure: mix('pressure') }
}
export const isBraking = (t: number) => { const s = ((t % LAP) + LAP) % LAP; return s >= BRAKING.start && s < BRAKING.end }
