/** The drive on the start page: a lap that begins again where it ends. It speeds up through the gears, and brakes hard. */

export const LAP = 26 // s
export const BRAKING = { start: 20, end: 24.5 }
const STEP = 0.04
const UP = [24, 45, 68, 88] // km/h at which the next gear follows
const DOWN = [16, 34, 52, 74] // and the one before

export interface Moment {
  way: number // m since the start of the lap
  speed: number // km/h
}

function calculate(): { moments: Moment[]; length: number } {
  let [speed, gear, way, shifting] = [28, 2, 0, 0]
  let moments: Moment[] = []
  // The first laps only find the speed at which the end fits the start.
  for (let lap = 0; lap < 4; lap++) {
    moments = []
    way = 0
    for (let i = 0; i < Math.round(LAP / STEP); i++) {
      const t = i * STEP
      const braking = t >= BRAKING.start && t < BRAKING.end
      moments.push({ way, speed })
      shifting = Math.max(shifting - STEP, 0)
      if (braking) speed -= 21 * STEP * Math.min((t - BRAKING.start) * 2.2, (BRAKING.end - t) * 1.6, 1)
      // Less and less, the faster it is. Nothing while the clutch is open.
      else if (!shifting) speed += 13 * STEP * Math.max(1 - speed / 112, 0) ** 0.6 * Math.min((t - BRAKING.end + LAP) % LAP, 1)
      if (gear < 5 && !braking && speed > UP[gear - 1]!) { gear++; shifting = 0.5 }
      if (gear > 1 && braking && speed < DOWN[gear - 2]!) gear--
      way += (speed / 3.6) * STEP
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
  return { way: mix('way'), speed: mix('speed') }
}
export const isBraking = (t: number) => { const s = ((t % LAP) + LAP) % LAP; return s >= BRAKING.start && s < BRAKING.end }
