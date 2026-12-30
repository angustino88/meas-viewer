import {
  BackSide, BoxGeometry, BufferGeometry, CanvasTexture, CapsuleGeometry, CylinderGeometry, DataTexture, DoubleSide, Float32BufferAttribute, Group, LatheGeometry, LinearFilter, LinearMipmapLinearFilter, type Material, Mesh, MeshBasicMaterial,
  MeshPhysicalMaterial, MeshStandardMaterial, PlaneGeometry, RepeatWrapping, RGBAFormat, Shape, ShapeGeometry, SphereGeometry, SRGBColorSpace, TorusGeometry, Vector2, Vector3,
} from 'three'
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js'
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js'
import type { CarLamp, Door } from '../../api/types'
import { AXLE } from './surroundings'

/** x ahead, y to the left, z up from the road, in metres. */
export type Kind = 'car' | 'truck' | 'bike' | 'person' | 'box'
export const SIZE: Record<Kind, [number, number, number]> = { car: [4.55, 1.8, 1.45], truck: [10, 2.5, 3.4], bike: [1.8, 0.6, 1.75], person: [0.5, 0.5, 1.78], box: [1, 1, 1] }

export interface Look { body: Material; cloth: Material; glass: Material; tyre: Material; rim: Material; lamp: Material; light: Material; dark: Material }
export const RED = '#e5231b'
export const flat = (color: string) => new MeshBasicMaterial({ color, side: DoubleSide, toneMapped: false })
/** Everything is neutral. Only the sensors have colors. */
export const look = (paint: string): Look => ({
  body: new MeshPhysicalMaterial({ color: paint, metalness: 0.15, roughness: 0.42, clearcoat: 0.8, clearcoatRoughness: 0.12 }),
  cloth: new MeshStandardMaterial({ color: paint, roughness: 0.85 }),
  glass: new MeshStandardMaterial({ color: '#0c1115', roughness: 0.12, metalness: 0.1, envMapIntensity: 0.55 }),
  tyre: new MeshStandardMaterial({ color: '#17191c', roughness: 0.92 }), rim: new MeshStandardMaterial({ color: '#b9c0c6', metalness: 0.85, roughness: 0.3 }),
  lamp: new MeshStandardMaterial({ color: '#6d1518', roughness: 0.25 }), light: new MeshStandardMaterial({ color: '#f4f8fb', roughness: 0.15, emissive: '#dfe9f0', emissiveIntensity: 0.35 }),
  dark: new MeshStandardMaterial({ color: '#1d2126', roughness: 0.75 }),
})

export function solid(geometry: BufferGeometry, material: Material, x = 0, y = 0, z = 0) {
  const mesh = new Mesh(geometry, material)
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  return mesh
}
export const box = (length: number, width: number, height: number, material: Material, x: number, y: number, z: number, round = 0) =>
  solid(round ? new RoundedBoxGeometry(length, width, height, 3, round) : new BoxGeometry(length, width, height), material, x, y, z)

/** A smooth curve through [x, value] that never swings beyond them (Fritsch and Carlson). */
export function smooth(points: [number, number][]): (x: number) => number {
  const slope = points.slice(1).map(([x, v], i) => (v - points[i]![1]) / (x - points[i]![0]))
  const tangent = points.map((_, i) => { const [a, b] = [slope[i - 1], slope[i]]; return a === undefined ? b! : b === undefined ? a : a * b <= 0 ? 0 : (2 * a * b) / (a + b) })
  return (x) => {
    let i = 0
    while (i < points.length - 1 && points[i + 1]![0] <= x) i++
    const [[x0, v0], next] = [points[i]!, points[i + 1]]
    if (!next || x <= x0) return v0
    const h = next[0] - x0
    const t = (x - x0) / h
    return v0 * (1 + 2 * t) * (1 - t) ** 2 + tangent[i]! * h * t * (1 - t) ** 2 + next[1] * t * t * (3 - 2 * t) + tangent[i + 1]! * h * t * t * (t - 1)
  }
}

/** The body of the car from its cross sections: up the side, along the window, over the roof, and down again. */
export const [BACK, NOSE, BASE] = [-0.9, 3.65, 2.7]
const TOP = smooth([[BACK, 0.94], [-0.78, 1.0], [-0.55, 1.07], [0.2, 1.36], [0.8, 1.45], [1.35, 1.43], [1.62, 1.385], [2.5, 0.985], [2.65, 0.95], [3.2, 0.85], [3.5, 0.755], [NOSE, 0.66]])
const BELT = smooth([[BACK, 0.86], [0, 0.93], [1.5, 0.905], [2.5, 0.86], [3.2, 0.755], [NOSE, 0.58]])
const WIDE = smooth([[BACK, 0.77], [-0.65, 0.865], [0, 0.9], [BASE, 0.9], [3.15, 0.875], [3.45, 0.79], [NOSE, 0.64]])
const ROOF = smooth([[BACK, 0.62], [-0.55, 0.66], [0.2, 0.6], [1.5, 0.59], [2.5, 0.7], [3.2, 0.68], [NOSE, 0.48]])
const LOW = smooth([[BACK, 0.34], [-0.6, 0.22], [0, 0.19], [BASE, 0.19], [3.4, 0.2], [NOSE, 0.27]])
const ARCH = 0.385
const [SIDE, WINDOW, OVER] = [14, 9, 8] // steps of each part
const SEAMS = [0.13, 1.0, 2.1] // of the doors

type Skin = 'body' | 'glass' | 'lamp' | 'light' | 'dark'
/** What can be opened, with its edge that stays in its place, and how far it turns. */
export const HINGES: Record<Door, { at: [number, number, number]; around: 'y' | 'z'; angle: number }> = {
  door_fl: { at: [2.1, 0.88, 0], around: 'z', angle: -1.05 }, door_fr: { at: [2.1, -0.88, 0], around: 'z', angle: 1.05 },
  door_rl: { at: [1.0, 0.88, 0], around: 'z', angle: -1.05 }, door_rr: { at: [1.0, -0.88, 0], around: 'z', angle: 1.05 },
  trunk: { at: [0.12, 0, 1.33], around: 'y', angle: 1.05 }, hood: { at: [2.55, 0, 0.96], around: 'y', angle: -0.85 },
}
/** The body of the car: the whole one for the others, and the parts of the own one. The same for all cars. */
export const shellOf = () => (made ??= shell())
/** Of which part of the car a place in the shell is. k: how far up from the sill. */
function doorAt(x: number, k: number, left: boolean): Door | null {
  if (k > 0 && k < SIDE + WINDOW) {
    if (x > 1.005 && x < 2.095) return left ? 'door_fl' : 'door_fr'
    if (x > 0.135 && x < 0.995) return left ? 'door_rl' : 'door_rr'
  }
  if (x > 2.55 && x < 3.35 && k > SIDE) return 'hood'
  return (x < 0.12 && k >= SIDE + WINDOW) || (x < -0.5 && k > SIDE) ? 'trunk' : null
}
type Skins = Record<Skin, BufferGeometry>
/** whole: for the others. fixed and doors: the same in parts, for the own car. */
function shell(): { whole: Skins; fixed: Skins; doors: Record<Door, Skins> } {
  const xs = new Set<number>()
  for (let x = BACK; x < NOSE; x += 0.03) xs.add(x)
  for (const at of [0, BASE]) for (let a = 0; a <= 180; a += 9) xs.add(at + ARCH * Math.cos((a * Math.PI) / 180))
  for (const at of SEAMS) for (const d of [-0.005, 0.005]) xs.add(at + d)
  for (const x of [0.96, 1.04, -0.44, 2.2, -0.74, 3.3, NOSE - 1e-6]) xs.add(x)
  const stations = [...xs].sort((a, b) => a - b).filter((x, i, all) => !i || x - all[i - 1]! > 1e-4)

  const section = (x: number, scale = 1, at = x): Vector3[] => {
    const [top, belt, wide, roof] = [TOP(x), BELT(x), WIDE(x), ROOF(x)]
    const wheel = [0, BASE].reduce((z, w) => (Math.abs(x - w) < ARCH ? Math.max(z, AXLE + Math.sqrt(ARCH ** 2 - (x - w) ** 2)) : z), 0)
    const low = Math.max(LOW(x), wheel)
    const half: [number, number][] = []
    const sideAt = (z: number) => wide * (1 - 0.055 * Math.abs((z - 0.62) / 0.36) ** 2.2) - 0.012 * Math.exp(-(((z - 0.77) / 0.05) ** 2)) + (wheel ? 0.012 : 0)
    for (let i = 0; i <= SIDE; i++) { const z = low + ((belt - low) * i) / SIDE; half.push([sideAt(z), z]) }
    const from = sideAt(belt)
    const edge = belt + (top - belt) * 0.9
    for (let i = 1; i <= WINDOW; i++) { const v = i / WINDOW; half.push([from + (roof - from) * (0.8 * v + 0.2 * v * v), belt + (edge - belt) * (1.12 * v - 0.12 * v * v)]) }
    for (let i = 1; i <= OVER; i++) { const s = i / OVER; half.push([roof * (1 - s), edge + (top - edge) * (1 - (1 - s) ** 2.4)]) }
    const all = [...half, ...half.slice(0, -1).reverse().map(([y, z]) => [-y, z] as [number, number])]
    return all.map(([y, z]) => new Vector3(at, y * scale, 0.5 + (z - 0.5) * scale))
  }
  // Both ends are rounded.
  const rings = [section(BACK, 0.9, BACK), section(BACK, 0.96, BACK + 0.012), ...stations.slice(1).map((x) => section(x, 1, Math.min(Math.max(x, BACK + 0.035), NOSE - 0.035))), section(NOSE, 0.96, NOSE - 0.012), section(NOSE, 0.88, NOSE)]
  const at = [BACK, BACK, ...stations.slice(1), NOSE, NOSE]
  const count = rings[0]!.length
  const empty = (): Record<Skin, number[]> => ({ body: [], glass: [], lamp: [], light: [], dark: [] })
  const [index, fixed] = [empty(), empty()]
  const doors = Object.fromEntries(Object.keys(HINGES).map((x) => [x, empty()])) as Record<Door, ReturnType<typeof empty>>
  const skin = (x: number, row: number): Skin => {
    const k = Math.min(row, count - 2 - row) // the same on both sides
    if (k < SIDE) {
      if (SEAMS.some((s) => Math.abs(x - s) < 0.004) && k > 1) return 'dark'
      if (k < 1) return 'dark'
      if (k >= SIDE - 4 && k < SIDE - 1) return x > 3.3 ? 'light' : x < -0.74 ? 'lamp' : 'body'
      return 'body'
    }
    if (k < SIDE + WINDOW) {
      const v = k - SIDE
      return x > -0.44 && x < 2.2 && Math.abs(x - 1) > 0.04 && v > 0 && v < WINDOW - 1 && TOP(x) - BELT(x) > 0.15 ? 'glass' : 'body'
    }
    return (x > 1.66 && x < 2.47) || (x > -0.5 && x < 0.12 && k > SIDE + WINDOW) ? 'glass' : 'body'
  }
  for (let i = 1; i < rings.length; i++) for (let k = 0; k < count - 1; k++) {
    const [a, b, c, d] = [(i - 1) * count + k, i * count + k, i * count + k + 1, (i - 1) * count + k + 1]
    const x = (at[i - 1]! + at[i]!) / 2
    const [paint, door] = [skin(x, k), doorAt(x, Math.min(k, count - 2 - k), k < count / 2 - 1)]
    for (const part of [index, door ? doors[door] : fixed]) part[paint].push(a, c, b, a, d, c)
  }
  const points = rings.flat()
  for (const [ring, front] of [[0, false], [rings.length - 1, true]] as const) { // closes the ends
    const middle = points.length
    points.push(new Vector3(front ? NOSE + 0.004 : BACK - 0.004, 0, 0.55))
    for (let k = 0; k < count; k++) { const [a, b] = [ring * count + k, ring * count + ((k + 1) % count)]; for (const part of [index, fixed]) part.body.push(...(front ? [a, b, middle] : [a, middle, b])) }
  }
  const whole = new BufferGeometry()
  whole.setAttribute('position', new Float32BufferAttribute(points.flatMap((p) => p.toArray()), 3))
  whole.setIndex(Object.values(index).flat())
  whole.computeVertexNormals() // over all parts, so that no edge is seen between them
  const parts = (index: Record<Skin, number[]>, alone = false) => Object.fromEntries(Object.entries(index).map(([name, i]) => {
    const part = new BufferGeometry()
    part.setAttribute('position', whole.getAttribute('position'))
    part.setAttribute('normal', whole.getAttribute('normal'))
    part.setIndex(i)
    return [name, alone ? part.toNonIndexed() : part] // alone: only with its own points
  })) as Skins
  return { whole: parts(index), fixed: parts(fixed), doors: Object.fromEntries(Object.entries(doors).map(([name, i]) => [name, parts(i, true)])) as Record<Door, Skins> }
}
let made: ReturnType<typeof shell> | null = null // the same for all cars

/** A tyre with round shoulders, and a rim with ten spokes. Its axis is y. */
export function wheel(m: Look, x: number, y: number, radius = AXLE, width = 0.22) {
  const [w, r] = [width / 2, radius * 0.68]
  const tyre = new LatheGeometry([[r, -w], [radius * 0.93, -w], [radius * 0.985, -w * 0.86], [radius, -w * 0.6], [radius, w * 0.6], [radius * 0.985, w * 0.86], [radius * 0.93, w], [r, w]].map(([a, b]) => new Vector2(a, b)), 36)
  const outside = Math.sign(y || 1)
  const parts: BufferGeometry[] = [new CylinderGeometry(radius * 0.16, radius * 0.16, 0.03, 16).translate(0, outside * w * 0.8, 0), new LatheGeometry([[r * 0.93, 0], [r, 0], [r, 0.03], [r * 0.93, 0.03]].map(([a, b]) => new Vector2(a, b! - 0.015)), 36).translate(0, outside * w * 0.92, 0)]
  for (let i = 0; i < 10; i++) parts.push(new BoxGeometry(radius * 0.055, 0.025, r * 0.86).translate((i % 2 ? 1 : -1) * radius * 0.05, outside * w * 0.82, r * 0.5).rotateY(((Math.floor(i / 2) * 2) / 5) * Math.PI))
  const group = new Group()
  group.add(solid(tyre, m.tyre), new Mesh(mergeGeometries(parts.map((p) => { const one = p.toNonIndexed(); one.deleteAttribute('uv'); return one })), m.rim), new Mesh(new CylinderGeometry(r, r, width * 0.5, 24), m.dark))
  group.position.set(x, y, radius)
  return group
}

export interface CarModel { group: Group; front: Group[]; wheels: { place: 'fl' | 'fr' | 'rl' | 'rr'; tyre: Mesh[] }[]; lamps: Mesh[]; heads: Mesh[]; turns?: Record<'left' | 'right', Mesh[]>; doors: Partial<Record<Door, Group>>; inside: Group }
/** A car with the middle of its rear axle at 0. opens: with doors that can be opened, which only the own one needs. */
export function car(m: Look, opens = false): CarModel {
  const all = shellOf()
  const skins = opens ? all.fixed : all.whole
  const lamp = solid(skins.lamp, m.lamp)
  const head = solid(skins.light, m.light)
  const bar = box(0.03, 1.3, 0.035, m.lamp, BACK - 0.002, 0, 0.8, 0.012)
  const ends = [-1, 1].map((s) => box(0.03, 0.3, 0.09, m.lamp, BACK, s * 0.5, 0.795, 0.014))
  const group = new Group()
  group.add(
    solid(skins.body, m.body), solid(skins.glass, m.glass), solid(skins.dark, m.dark), head, lamp, bar, ...ends,
    box(3.9, 1.32, 0.5, m.dark, 1.35, 0, 0.46), // below the body, behind the wheels
    box(0.03, 1.15, 0.13, m.dark, BACK + 0.002, 0, 0.42, 0.014), box(0.012, 0.46, 0.1, m.light, BACK - 0.008, 0, 0.6), box(0.03, 0.92, 0.12, m.dark, NOSE - 0.004, 0, 0.4, 0.014), box(0.02, 0.62, 0.02, m.light, NOSE, 0, 0.55, 0.008),
  )
  const model: CarModel = { group, front: [], wheels: [], lamps: [lamp, bar, ...ends], heads: [head], doors: {}, inside: new Group() }
  if (opens) {
    const lining = new MeshStandardMaterial({ color: '#2b3036', roughness: 0.9, side: BackSide })
    for (const [name, { at }] of Object.entries(HINGES) as [Door, (typeof HINGES)[Door]][]) {
      const door = new Group()
      door.position.set(...at)
      for (const skin of ['body', 'glass'] as const) if (all.doors[name][skin].getAttribute('position').count) door.add(solid(all.doors[name][skin], m[skin], ...(at.map((v) => -v) as [number, number, number])))
      // What one sees of an open door from its other side
      door.add(...door.children.map((x) => { const back = new Mesh((x as Mesh).geometry, lining); back.position.copy(x.position); return back }))
      model.doors[name] = door
      group.add(door)
    }
    // Only seen through what is open: the other side of the body, and the seats
    const seat = new MeshStandardMaterial({ color: '#59626b', roughness: 0.9 })
    model.inside.add(...Object.values(all.fixed).filter((x) => x.index!.count).map((x) => new Mesh(x, lining)))
    for (const [x, y, wide] of [[1.42, 0.36, 0.5], [1.42, -0.36, 0.5], [0.5, 0, 1.2]] as const) {
      const back = box(0.13, wide, 0.56, seat, x - 0.3, y, 1.0, 0.05)
      back.rotation.y = -0.22
      model.inside.add(box(0.5, wide, 0.16, seat, x, y, 0.74, 0.05), back)
    }
    for (const x of [0, BASE]) for (const y of [-0.74, 0.74]) model.inside.add(box(0.8, 0.24, 0.02, m.dark, x, y, 0.705)) // above the wheels, so that the road is not seen there
    model.inside.visible = false
    group.add(model.inside)
  }
  for (const [name, sign] of [['l', 1], ['r', -1]] as const) {
    for (const [axle, x] of [['f', BASE], ['r', 0]] as const) {
      const one = wheel(m, x, sign * 0.775)
      model.wheels.push({ place: `${axle}${name}`, tyre: [one.children[0] as Mesh] })
      if (x) model.front.push(one)
      group.add(one)
    }
    const mirror = solid(new SphereGeometry(1, 18, 12), m.body, 2.02, sign * 0.915, 0.97)
    mirror.scale.set(0.07, 0.085, 0.058)
    const [front, rear] = [model.doors[`door_f${name}`], model.doors[`door_r${name}`]]
    const [low, high] = [0.32, 1.2].map((x) => box(0.17, 0.02, 0.022, m.rim, x, sign * 0.895, 0.8, 0.009))
    for (const [door, ...parts] of [[front, mirror, high!], [rear, low!]] as const) for (const x of parts) {
      if (door) x.position.sub(door.position)
      ;(door ?? group).add(x)
    }
  }
  return model
}

/** Opens these, and closes the others. */
export function openDoors({ doors, inside }: CarModel, open: Door[]) {
  for (const [name, door] of Object.entries(doors) as [Door, Group][]) door.rotation[HINGES[name].around] = open.includes(name) ? HINGES[name].angle : 0
  inside.visible = open.length > 0
}

const LIT = (color: string) => new MeshBasicMaterial({ color, toneMapped: false })
/** Lamps of the own car that are only seen while they are on, and their light on the road. The brake light is always there. */
export function lampsOf(): Record<Exclude<CarLamp, 'brake_light'>, Group> {
  const [amber, white, red] = [LIT('#ff9a0a'), LIT('#fff6d8'), LIT('#ff2718')]
  const both = (make: (sign: number) => Mesh[]) => new Group().add(...make(1), ...make(-1))
  const turn = (s: number) => new Group().add(
    box(0.05, 0.2, 0.1, amber, BACK + 0.02, s * 0.67, 0.72, 0.02), box(0.24, 0.05, 0.07, amber, 3.38, s * 0.79, 0.62, 0.02), Object.assign(box(0.1, 0.035, 0.03, amber, 2.05, s * 0.985, 0.97, 0.012), { name: 'mirror' }),
  )
  return {
    left: turn(1), right: turn(-1),
    low_beam: both((s) => [beam(s * 0.6, 20, 0.34, 0.5)]), high_beam: both((s) => [beam(s * 0.5, 42, 0.17, 0.5)]),
    fog_front: both((s) => [box(0.05, 0.2, 0.09, white, NOSE - 0.02, s * 0.5, 0.36, 0.02), beam(s * 0.62, 9, 0.75, 0.4)]),
    fog_rear: new Group().add(box(0.04, 0.2, 0.08, red, BACK - 0.01, 0, 0.42, 0.015)),
  }
}
/** Light on the road, which ends softly to all sides. No signal says how far it really reaches. */
function beam(y: number, reach: number, half: number, strength: number): Mesh {
  const [v, colors, rows, columns]: [number[], number[], number, number] = [[], [], 10, 12]
  const point = (i: number, k: number) => {
    const [r, a] = [(i / rows) * reach, (k / columns) * 2 - 1]
    v.push(NOSE + r * Math.cos(a * half), y + r * Math.sin(a * half), 0.02)
    colors.push(1, 1, 1, strength * (1 - i / rows) ** 1.4 * (1 - a * a))
  }
  for (let i = 0; i < rows; i++) for (let k = 0; k < columns; k++) for (const [a, b] of [[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]] as const) point(i + a, k + b)
  const geometry = onRoad(v)
  geometry.setAttribute('color', new Float32BufferAttribute(colors, 4))
  return new Mesh(geometry, new MeshBasicMaterial({ color: '#ffdf8a', vertexColors: true, transparent: true, depthWrite: false, toneMapped: false }))
}

function truck(m: Look): Group {
  const [length, width, height] = SIZE.truck
  const [group, cab, floor] = [new Group(), 2.0, 1.05]
  const [front, load] = [length / 2, length - 2.45]
  group.add(
    box(load, width, height - floor, m.body, -length / 2 + load / 2, 0, (height + floor) / 2, 0.05), box(cab, width * 0.97, 2.45, m.body, front - cab / 2, 0, 1.72, 0.16), box(cab * 0.8, width * 0.86, 0.42, m.body, front - cab * 0.6, 0, 3.02, 0.18),
    box(length - 0.5, 0.9, 0.24, m.dark, -0.15, 0, 0.9), box(0.05, width * 0.84, 0.82, m.glass, front - 0.012, 0, 2.18, 0.02), box(0.05, width * 0.7, 0.46, m.dark, front - 0.01, 0, 1.3, 0.02), box(0.16, width * 0.96, 0.34, m.dark, front - 0.09, 0, 0.6, 0.06),
    box(0.1, width * 0.95, 0.12, m.dark, -front + 0.06, 0, 0.6, 0.03), // to keep cars from driving below it
  )
  for (const sign of [-1, 1]) {
    for (const x of [-front + 1.1, -front + 2.25, front - 1.25]) group.add(wheel(m, x, sign * (width / 2 - 0.17), 0.48, 0.3))
    group.add(
      box(0.8, 0.03, 0.72, m.glass, front - 0.72, sign * width * 0.483, 2.14, 0.012), box(3.1, 0.05, 0.5, m.body, 0.6, sign * (width / 2 - 0.04), 0.74, 0.02), box(0.06, 0.42, 0.15, m.light, front - 0.005, sign * (width / 2 - 0.35), 0.84, 0.025),
      box(0.04, 0.34, 0.14, m.lamp, -front + 0.02, sign * (width / 2 - 0.25), 0.8, 0.015), box(0.1, 0.12, 0.5, m.dark, front - 0.2, sign * (width / 2 + 0.02), 2.2, 0.04),
    )
  }
  return group
}

function limb(m: Look, radius: number, ...points: [number, number, number][]) {
  const group = new Group()
  for (let i = 1; i < points.length; i++) {
    const [a, b] = [new Vector3(...points[i - 1]!), new Vector3(...points[i]!)]
    const mesh = solid(new CapsuleGeometry(radius * (i > 1 ? 0.82 : 1), a.distanceTo(b), 6, 14), m.cloth)
    mesh.position.copy(a).lerp(b, 0.5)
    mesh.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), b.sub(a).normalize())
    group.add(mesh)
  }
  return group
}
/** From the hips to the shoulders. */
function torso(m: Look, x: number, z: number, lean = 0) {
  const mesh = solid(new LatheGeometry([[0, 0], [0.13, 0.01], [0.155, 0.08], [0.135, 0.22], [0.165, 0.42], [0.15, 0.52], [0.06, 0.575], [0.05, 0.64], [0, 0.65]].map(([a, b]) => new Vector2(a, b)), 24).rotateX(Math.PI / 2).scale(0.78, 1.25, 1), m.cloth, x, 0, z)
  mesh.rotation.y = lean
  return mesh
}
const head = (m: Look, x: number, z: number) => { const mesh = solid(new SphereGeometry(0.105, 24, 18), m.cloth, x, 0, z); mesh.scale.set(1.05, 0.88, 1.2); return mesh }

function person(m: Look): Group {
  const group = new Group()
  group.add(
    torso(m, 0, 0.88), head(m, 0.015, 1.655), limb(m, 0.078, [0, 0.09, 0.92], [0.17, 0.09, 0.52], [0.15, 0.09, 0.1]), limb(m, 0.078, [0, -0.09, 0.92], [-0.05, -0.09, 0.5], [-0.27, -0.09, 0.14]),
    limb(m, 0.066, [0, -0.135, 1.375], [0, 0.135, 1.375]), limb(m, 0.05, [0, 0.185, 1.36], [-0.1, 0.215, 1.12], [-0.05, 0.2, 0.88]), limb(m, 0.05, [0, -0.185, 1.36], [0.08, -0.215, 1.12], [0.21, -0.19, 0.95]),
    box(0.25, 0.09, 0.075, m.dark, 0.2, 0.09, 0.04, 0.03), box(0.25, 0.09, 0.075, m.dark, -0.24, -0.09, 0.05, 0.03),
  )
  return group
}

/** A bicycle or a motorcycle with the one who rides it. */
function bike(m: Look): Group {
  const group = new Group()
  for (const x of [-0.56, 0.56]) {
    const spokes = Array.from({ length: 9 }, (_, i) => new BoxGeometry(0.008, 0.01, 0.62).rotateY((i / 9) * Math.PI))
    group.add(solid(new TorusGeometry(0.315, 0.025, 10, 40).rotateX(Math.PI / 2), m.tyre, x, 0, 0.34), new Mesh(mergeGeometries(spokes), m.rim).translateX(x).translateZ(0.34))
  }
  group.add(
    limb(m, 0.022, [-0.56, 0, 0.34], [-0.2, 0, 0.84]), limb(m, 0.022, [-0.18, 0, 0.78], [0.42, 0, 0.82], [-0.05, 0, 0.32], [-0.56, 0, 0.34]), limb(m, 0.022, [-0.2, 0, 0.84], [-0.05, 0, 0.32]), limb(m, 0.022, [0.56, 0, 0.34], [0.4, 0, 1.02]),
    limb(m, 0.018, [0.4, -0.27, 1.03], [0.4, 0.27, 1.03]), box(0.24, 0.14, 0.05, m.dark, -0.2, 0, 0.87, 0.02), torso(m, -0.16, 0.9, 0.42), head(m, 0.17, 1.625),
  )
  for (const y of [-1, 1]) group.add(limb(m, 0.07, [-0.14, y * 0.09, 0.93], [0.2, y * 0.1, 0.78], [y * 0.12, y * 0.11, 0.3 + y * 0.08]), limb(m, 0.045, [0.07, y * 0.17, 1.38], [0.2, y * 0.27, 1.15], [0.39, y * 0.25, 1.06]))
  return group
}

/** Another road user, with its middle at 0. It is scaled from SIZE to what the sensor says. */
export function other(kind: Kind, m: Look): Group {
  const inside = kind === 'car' ? car(m).group : kind === 'truck' ? truck(m) : kind === 'bike' ? bike(m) : kind === 'person' ? person(m) : new Group().add(box(1, 1, 1, m.cloth, 0, 0, 0.5))
  if (kind === 'car') inside.position.x = -(BACK + NOSE) / 2
  return new Group().add(inside)
}

type Point = { x: number; y: number } | null
/** A band on the road along these points. null is a gap, which has no area. */
export function band(points: Point[], width: number, z: number): BufferGeometry {
  const v: number[] = []
  const sides = points.map((p, i) => {
    if (!p) return null
    const [a, b] = [points[i - 1] ?? p, points[i + 1] ?? p]
    const length = Math.hypot(b.x - a.x, b.y - a.y) || 1
    return [((a.y - b.y) / length) * (width / 2), ((b.x - a.x) / length) * (width / 2)] as const
  })
  for (let i = 1; i < points.length; i++) {
    const [a, b, s, t] = [points[i - 1], points[i], sides[i - 1], sides[i]]
    if (!a || !b || !s || !t) { v.push(...new Array<number>(18).fill(0)); continue }
    const c = [[a.x + s[0], a.y + s[1]], [a.x - s[0], a.y - s[1]], [b.x - t[0], b.y - t[1]], [b.x + t[0], b.y + t[1]]] as const
    for (const k of [0, 1, 2, 0, 2, 3] as const) v.push(c[k][0], c[k][1], z)
  }
  return onRoad(v)
}
const even = (v: number) => { const x = Math.min(Math.max(v, 0), 1); return x * x * (3 - 2 * x) }
/** How well a line can be seen at each place: it begins and ends softly, because a camera does not see it end there. */
export function fading(points: { x: number; y: number }[]): (p: { x: number; y: number }) => number {
  const [first, last] = [points[0]!, points.at(-1)!]
  const length = Math.hypot(last.x - first.x, last.y - first.y) || 1
  const [begins, ends] = [Math.min(1.5, length * 0.1), Math.min(15, length * 0.35)]
  return (p) => even(Math.hypot(p.x - first.x, p.y - first.y) / begins) * even(Math.hypot(p.x - last.x, p.y - last.y) / ends)
}
const SOFT = 0.35 // of the width, to each side, over which it goes over into the road
/** A band whose sides are soft, for a material with the opacity of each point. */
export function softBand(points: Point[], width: number, z: number, opacity: (p: { x: number; y: number }) => number): BufferGeometry {
  const [v, colors]: [number[], number[]] = [[], []]
  const rows = points.map((p, i) => {
    if (!p) return null
    const [a, b] = [points[i - 1] ?? p, points[i + 1] ?? p]
    const length = Math.hypot(b.x - a.x, b.y - a.y) || 1
    const [nx, ny] = [((a.y - b.y) / length) * width, ((b.x - a.x) / length) * width]
    const seen = opacity(p)
    return [[0.5 + SOFT, 0], [0.5 - SOFT / 2, seen], [SOFT / 2 - 0.5, seen], [-0.5 - SOFT, 0]].map(([side, o]) => [p.x + nx * side!, p.y + ny * side!, o!] as const)
  })
  for (let i = 1; i < rows.length; i++) {
    const [a, b] = [rows[i - 1], rows[i]]
    if (!a || !b) continue
    for (let k = 0; k < 3; k++) for (const [x, y, o] of [a[k]!, a[k + 1]!, b[k + 1]!, a[k]!, b[k + 1]!, b[k]!]) { v.push(x, y, z); colors.push(1, 1, 1, o) }
  }
  const geometry = onRoad(v)
  geometry.setAttribute('color', new Float32BufferAttribute(colors, 4))
  return geometry
}
function onRoad(v: number[]) {
  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new Float32BufferAttribute(v, 3))
  geometry.setAttribute('normal', new Float32BufferAttribute(v.map((_, i) => (i % 3 === 2 ? 1 : 0)), 3))
  return geometry
}
/** A low wall along these points, for the edge of a road. */
export function wall(points: { x: number; y: number }[], width: number, height: number): BufferGeometry {
  const v: number[] = []
  const sides = points.map((p, i) => {
    const [a, b] = [points[i - 1] ?? p, points[i + 1] ?? p]
    const length = Math.hypot(b.x - a.x, b.y - a.y) || 1
    const [nx, ny] = [((a.y - b.y) / length) * (width / 2), ((b.x - a.x) / length) * (width / 2)]
    return [[p.x + nx, p.y + ny], [p.x - nx, p.y - ny]] as const
  })
  for (let i = 1; i < points.length; i++) {
    const [[a, b], [c, d]] = [sides[i - 1]!, sides[i]!]
    const face = (p: readonly number[], pz: number, q: readonly number[], qz: number, r: readonly number[], rz: number, s: readonly number[], sz: number) =>
      v.push(p[0]!, p[1]!, pz, q[0]!, q[1]!, qz, r[0]!, r[1]!, rz, p[0]!, p[1]!, pz, r[0]!, r[1]!, rz, s[0]!, s[1]!, sz)
    face(b, height, d, height, c, height, a, height)
    face(a, 0, a, height, c, height, c, 0)
    face(b, 0, d, 0, d, height, b, height)
  }
  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new Float32BufferAttribute(v, 3))
  geometry.computeVertexNormals()
  return geometry
}
/** The area between these points, on the road. */
export function area(points: { x: number; y: number }[], z: number): BufferGeometry {
  return new ShapeGeometry(new Shape(points.map((p) => new Vector2(p.x, p.y)))).translate(0, 0, z)
}

/** A pole with a sign that looks back to the car. Its middle is at 0, and the pole goes down from it. */
export function signPost(face: Material, m: Look): Group {
  const plate = new Mesh(new PlaneGeometry(1, 1).rotateX(Math.PI / 2).rotateZ(-Math.PI / 2), face)
  plate.position.x = -0.045
  plate.name = 'plate'
  const pole = solid(new CylinderGeometry(0.03, 0.03, 1, 10).rotateX(Math.PI / 2).translate(0, 0, -0.5), m.rim)
  pole.name = 'pole'
  return new Group().add(plate, pole)
}
/** What is drawn on a sign or a lamp. */
export function picture(size: number, draw: (ctx: CanvasRenderingContext2D, size: number) => void): CanvasTexture {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = size
  const ctx = canvas.getContext('2d')!
  ctx.translate(size / 2, size / 2)
  draw(ctx, size)
  const made = new CanvasTexture(canvas)
  made.colorSpace = SRGBColorSpace
  made.anisotropy = 8
  return made
}
export interface LightModel { group: Group; pole: Mesh; lamps: Record<'red' | 'yellow' | 'green', Mesh> }
/** A traffic light with its middle at 0, 0.9 m high, that looks back to the car. */
export function lightPost(m: Look): LightModel {
  const pole = solid(new CylinderGeometry(0.05, 0.05, 1, 12).rotateX(Math.PI / 2).translate(0, 0, -0.5), m.rim)
  const group = new Group().add(box(0.2, 0.34, 0.94, m.dark, 0, 0, 0, 0.05), pole)
  const lamp = (z: number) => {
    const one = new Mesh(new CylinderGeometry(0.105, 0.105, 0.02, 28).rotateZ(Math.PI / 2), m.tyre)
    one.position.set(-0.105, 0, z)
    const hood = solid(new CylinderGeometry(0.125, 0.125, 0.14, 24, 1, true, 0, Math.PI).rotateZ(Math.PI / 2), m.dark, -0.16, 0, z)
    group.add(one, hood)
    return one
  }
  return { group, pole, lamps: { red: lamp(0.29), yellow: lamp(0), green: lamp(-0.29) } }
}

/** From 0 along x, with its point at `length`. */
export function arrow(length: number): BufferGeometry {
  const tip = Math.min(length, 1.1)
  const [a, b] = [Math.max(length - tip, 0), 0.09]
  return onRoad([0, -b, 0, a, -b, 0, a, b, 0, 0, -b, 0, a, b, 0, 0, b, 0, a, -0.36, 0, length, 0, 0, a, 0.36, 0])
}

const texture = (data: Uint8Array<ArrayBuffer>, n: number) => {
  const made = new DataTexture(data, n, n, RGBAFormat)
  made.minFilter = LinearMipmapLinearFilter
  made.magFilter = LinearFilter
  made.generateMipmaps = true
  made.needsUpdate = true
  return made
}
/** The soft shadow right below something that stands on the road. */
export function contactShadow(): Mesh {
  const n = 64
  const data = new Uint8Array(n * n * 4)
  const fade = (i: number) => { const d = Math.min(i + 0.5, n - i - 0.5) / n; const t = Math.min(d / 0.22, 1); return t * t * (3 - 2 * t) }
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) data[(y * n + x) * 4 + 3] = 255 * fade(x) * fade(y)
  const mesh = new Mesh(new PlaneGeometry(1, 1), new MeshBasicMaterial({ map: texture(data, n), color: '#0b0f13', transparent: true, opacity: 0.5, depthWrite: false, toneMapped: false }))
  mesh.renderOrder = 1
  return mesh
}
/** The grain of the road, the same each time. */
export function grain() {
  const n = 256
  let seed = 7
  const data = new Uint8Array(n * n * 4)
  for (let i = 0; i < n * n; i++) {
    seed = (seed * 16807) % 2147483647
    const v = 205 + ((seed % 1000) / 1000) * 50
    data.set([v, v, v, 255], i * 4)
  }
  const made = texture(data, n)
  made.wrapS = made.wrapT = RepeatWrapping
  made.anisotropy = 8
  return made
}
