/** The drive on the start page: speeding up through the gears, and an emergency braking behind a truck. Calculated, so that all of its signals fit together. */

export const LENGTH = 40 // s
export const BRAKING = { start: 22, end: 26.5 }
const ABS = { start: 22.7, end: 25.7 }
const STEP = 0.04
const UP = [24, 45, 68, 88] // km/h at which the next gear follows
const DOWN = [16, 34, 52, 74] // and the one before
const RPM = [112, 62, 42, 31, 25] // for each km/h, by gear
const NEAREST = 10 // m to the truck at the end of the braking

export interface Moment {
  t: number
  speed: number // km/h
  left: number // of the front wheels
  right: number
  rpm: number
  torque: number // Nm
  accel: number // m/s²
  pressure: number // bar
  gear: number
  braking: boolean
  abs: boolean
  way: number // m
  gap: number // m to the truck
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

function calculate(): Moment[] {
  const list: Moment[] = []
  const [road, engine, load, wheelA, wheelB, valve] = [noise(7, 0.55), noise(11, 0.4), noise(23, 0.8), noise(31, 0.5), noise(47, 0.5), noise(59, 0.6)]
  let [speed, gear, way, shifting, rpm, pull, push] = [0, 1, 0, 0, 800, 0, 0]
  for (let i = 0; i <= LENGTH / STEP; i++) {
    const t = i * STEP
    const braking = t >= BRAKING.start && t < BRAKING.end
    const abs = t >= ABS.start && t < ABS.end
    const before = speed
    shifting = Math.max(shifting - STEP, 0)
    const drives = t > 1.5 && !braking && !shifting
    if (braking) speed -= 21 * STEP * Math.min((t - BRAKING.start) * 2.2, (BRAKING.end - t) * 1.6, 1)
    // Less and less, the faster it is. Nothing while the clutch is open.
    else if (drives) speed += (t < BRAKING.start ? 13 : 8) * STEP * Math.max(1 - speed / 112, 0) ** 0.6 * Math.min(t < BRAKING.start ? t - 1.5 : t - BRAKING.end, 1)
    if (gear < 5 && !braking && speed > UP[gear - 1]!) { gear++; shifting = 0.5 }
    if (gear > 1 && braking && speed < DOWN[gear - 2]!) gear--
    way += (speed / 3.6) * STEP
    rpm += (Math.max(speed * RPM[gear - 1]!, 800) - rpm) * 0.45
    const moving = Math.min(speed / 20, 1)
    pull += ((drives ? 235 - speed * 0.9 : braking ? -35 : 12) - pull) * 0.3
    push += ((braking ? 92 * Math.min((BRAKING.end - t) * 1.6, 1) : 0) - push) * 0.18
    // The valves let the pressure go when a wheel is about to lock, about four times a second.
    const [a, b] = [Math.sin(t * 25), Math.sin(t * 25 + 2.2)].map((x) => (abs ? Math.max(x, 0) ** 1.5 : 0)) as [number, number]
    list.push({
      t, speed, gear, braking, abs, way, gap: NEAREST,
      left: Math.max(speed * (1 - 0.34 * a) + wheelA(0.7) * moving, 0), right: Math.max(speed * (1 - 0.28 * b) + wheelB(0.7) * moving, 0),
      rpm: rpm + engine(28), torque: pull + load(9) * (0.3 + moving),
      accel: (speed - before) / 3.6 / STEP + road(0.32) * (0.15 + moving) + (a + b) * 1.1, pressure: Math.max(push * (1 - 0.38 * Math.max(a, b)) + valve(1.2) * (push > 3 ? 1 : 0), 0),
    })
  }
  // The truck drives as fast as the car after the braking, and that is why it brakes.
  const at = Math.round(BRAKING.end / STEP)
  for (let i = at - 1; i >= 0; i--) list[i]!.gap = list[i + 1]!.gap + (Math.max(list[i]!.speed - list[at]!.speed, 0) / 3.6) * STEP
  return list
}

export const DRIVE = calculate()
const indexAt = (t: number) => Math.min(Math.max(Math.round(t / STEP), 0), DRIVE.length - 1)
export const momentAt = (t: number) => DRIVE[indexAt(t)]!

/** A curve as an SVG path. */
export const curve = (read: (m: Moment) => number, x: (t: number) => number, y: (value: number) => number) =>
  `M${DRIVE.map((m) => `${x(m.t).toFixed(1)} ${y(read(m)).toFixed(1)}`).join('L')}`

/** The time ranges in which a state stays the same. */
export function phases<T>(read: (m: Moment) => T): { from: number; to: number; value: T }[] {
  const list: { from: number; to: number; value: T }[] = []
  for (const m of DRIVE) {
    const [value, last] = [read(m), list.at(-1)]
    if (last) last.to = m.t
    if (last?.value !== value) list.push({ from: m.t, to: m.t, value })
  }
  return list
}

export interface Frame { id: string; name: string; bytes: { hex: string; changed: boolean }[] }
/** The same values as they would be on the CAN bus. */
export function framesAt(t: number): Frame[] {
  const i = indexAt(t)
  const old = contents(i - 1)
  return contents(i).map(({ id, name, bytes }, k) => ({ id, name, bytes: bytes.map((b, n) => ({ hex: b.toString(16).toUpperCase().padStart(2, '0'), changed: b !== old[k]!.bytes[n] })) }))
}
function contents(i: number) {
  const m = DRIVE[Math.max(i, 0)]!
  const pack = (...values: number[]) => [...values.flatMap((v) => { const raw = Math.round(v) & 0xffff; return [raw >> 8, raw & 0xff] }), m.gear * 16 + Number(m.braking) * 2 + Number(m.abs), Math.max(i, 0) % 15]
  return [
    { id: '100', name: 'EngineStatus', bytes: pack(m.rpm * 4, m.torque * 2, 0x5f00) },
    { id: '200', name: 'VehicleMotion', bytes: pack(m.speed * 100, m.accel * 1000, 0) },
    { id: '210', name: 'BrakeStatus', bytes: pack(m.left * 100, m.right * 100, m.pressure * 100) },
  ]
}
