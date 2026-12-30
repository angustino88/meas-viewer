import {
  Box3, Matrix4, type Object3D, type Ray, Raycaster, Vector2,
  ACESFilmicToneMapping, BackSide, BoxGeometry, type BufferGeometry, Color, DirectionalLight, DoubleSide, ExtrudeGeometry, Float32BufferAttribute, Fog, Group, HemisphereLight, type Material, Mesh, MeshBasicMaterial, MeshStandardMaterial,
  PCFShadowMap, PerspectiveCamera, PlaneGeometry, PMREMGenerator, RingGeometry, Scene as World, Shape, SphereGeometry, type Texture, Vector3, WebGLRenderer,
} from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import { LineMaterial } from 'three/examples/jsm/lines/LineMaterial.js'
import { LineSegments2 } from 'three/examples/jsm/lines/LineSegments2.js'
import { LineSegmentsGeometry } from 'three/examples/jsm/lines/LineSegmentsGeometry.js'
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js'
import type { CarLamp, VehicleData } from '../../api/types'
import { apart, drivingCar } from './carModel'
import { area, arrow, BACK, band, car, type CarModel, contactShadow, fading, flat, grain, type Kind, lampsOf, type LightModel, lightPost, type Look, look, NOSE, openDoors, other, picture, RED, signPost, SIZE, softBand, wall } from './models3d'
import type { Lamp, Light, Sign } from './roadside'
import { drawSign, LAMPS, written } from './signs'
import { seenId } from './sources'
import { AXLE, dashes, FRONT, liveText, metres, nameOf, REAR, type Scene, type Seen } from './surroundings'
import { type Camera3D, ownSpeed, type Pose } from './vehicle'

/** Everything is in metres from the own car: x ahead, y to the left, z up from the road below the rear axle. */
export const CAMERAS = {
  behind: { label: 'Behind', title: 'From behind the car', view: { from: [-9.2, 3.2, 4.7], to: [12, 0.6, 0.2] } },
  driver: { label: 'Driver', title: 'What the driver sees', view: { from: [1.05, 0.36, 1.24], to: [26, 0.15, 0.4] } },
  side: { label: 'Side', title: 'From the right side', view: { from: [4, -19, 6], to: [10, 0, 0] } },
  above: { label: 'Above', title: 'From above, with the road ahead at the top', view: { from: [10.9, 0, 52], to: [11, 0, 0] } },
} satisfies Record<string, { label: string; title: string; view: Camera3D }>
const RINGS = [10, 25, 50, 100] // m from the front bumper
const GRID = 10 // m
const OWN_WIDE = 70 // px, half of the longest label of the own car
const ROOF = new Vector3(0.1, 0, 1.45) // of the own car, where its speed is written
const CORNERS = [REAR, FRONT].flatMap((x) => [-0.9, 0.9].flatMap((y) => [0, 1.45].map((z) => new Vector3(x, y, z))))
const [SIGN_UP, LIGHT_UP] = [2.2, 2.9] // m above the road, when the sensor does not say how high they are
const ABOVE_ROAD = 4.3 // m. Higher signs hang above the road, where no pole can stand
const [SIGN_PIXELS, SIGN_GROWS] = [40, 4] // how high a sign is on the screen at least, and how many times larger it gets for that at most
const COLORS = {
  light: { sky: '#c9d5df', haze: '#e9eef2', ground: '#b9c2ca', grid: '#98a5b0', lane: '#7f8a93', driven: '#6f7d89', coming: '#ffffff', own: '#dfe3e7', others: '#87929c', people: '#7b8894', lines: '#36424d', rings: '#7f8d99', arrow: '#36424d' },
  dark: { sky: '#0d1217', haze: '#1c242c', ground: '#2a333c', grid: '#46535f', lane: '#4a545d', driven: '#8796a4', coming: '#c3ccd4', own: '#e4e8ec', others: '#6f7b86', people: '#8a96a1', lines: '#c3ced8', rings: '#7d8b98', arrow: '#c3ced8' },
}

const KINDS: Record<string, Kind> = { Car: 'car', Truck: 'truck', Motorcycle: 'bike', Bicycle: 'bike', Pedestrian: 'person' }
/** What is drawn for one thing: from the first sensor that knows what it is, turned to where it drives. */
export function shapeOf(group: Seen[]): { kind: Kind; at: Seen; heading: number; scale: [number, number, number] } {
  const at = group.find((o) => KINDS[o.name]) ?? group[0]!
  const kind = KINDS[at.name] ?? 'box'
  const moves = group.find((o) => o.moves !== null)?.moves ?? 0
  // Without a direction from the sensor, a car can only be told from the front or from behind.
  const guessed = kind === 'person' ? moves : Math.abs(moves) > Math.PI / 2 ? Math.PI : 0
  const [length, width, height] = SIZE[kind]
  return { kind, at, heading: group.find((o) => o.heading !== null)?.heading ?? guessed, scale: kind === 'person' ? [1, 1, at.height / height] : [at.length / length, at.width / width, at.height / height] }
}
/** The number of samples of the path that are already driven at t. */
export const drivenAt = (t_ns: number[], t: number) => { const next = t_ns.findIndex((x) => x > t); return next < 0 ? t_ns.length : next }
/** Whether one looks from inside of the own car, which would then hide everything. */
export const inside = ({ x, y, z }: { x: number; y: number; z: number }) => x > REAR && x < FRONT && Math.abs(y) < 0.9 && z < 1.5

/** How large a sign is drawn, in m: as it is, but further away it would be too small to read. `pixels` is how many 1 m has in a distance of 1 m. */
export const signSize = (size: number, distance: number, pixels: number) => Math.min(Math.max(size, (SIGN_PIXELS * distance) / pixels), size * SIGN_GROWS)

const edges = () => {
  const c = (i: number) => [(i & 1 ? 1 : -1) / 2, (i & 2 ? 1 : -1) / 2, i & 4 ? 1 : 0]
  return new LineSegmentsGeometry().setPositions([[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]].flatMap(([a, b]) => [...c(a!), ...c(b!)]))
}

/** Parts that are used again in the next picture, so that nothing is built while it plays. */
class Pool<T extends { visible: boolean }> {
  private used = 0
  private readonly all: T[] = []
  constructor(private readonly make: () => T) {}
  next(): T {
    const one = (this.all[this.used++] ??= this.make())
    one.visible = true
    return one
  }
  start() {
    this.used = 0
    for (const one of this.all) one.visible = false
  }
}

interface Label { at: Vector3; text: string; more: string; colors: string[]; ring?: true; own?: true; watched?: boolean }
export interface Picture { path: VehicleData; pose: Pose | null; t: number | undefined; scene: Scene | null; colorOf: (sensor: string) => string | null; marked?: ReadonlyMap<string, string> }

export class View3D {
  private readonly renderer: WebGLRenderer
  private readonly world = new World()
  private readonly camera = new PerspectiveCamera(40, 1, 0.1, 900)
  private readonly controls: OrbitControls
  private readonly colors: (typeof COLORS)['light']
  private own: CarModel
  private readonly lit: ReturnType<typeof lampsOf>
  private readonly looks: { others: Look; people: Look; red: Material; brake: Material; head: Material; turn: Material }
  private readonly lane: MeshStandardMaterial
  private readonly arrows: MeshBasicMaterial
  private readonly places = new Group() // of the path, which does not move with the car
  private readonly grid = new Mesh<BufferGeometry, Material>()
  private readonly way = new Mesh<BufferGeometry, Material[]>()
  private readonly sky: Mesh
  private readonly around: Texture
  private readonly models = new Map<Kind, Pool<Group>>()
  private readonly boxes = new Map<string, Pool<Group>>()
  private readonly shadows: Pool<Mesh>
  private readonly flats = new Map<string, MeshBasicMaterial>()
  private readonly softs = new Map<string, MeshBasicMaterial>() // for lines that end softly
  private readonly signs = new Map<string, Pool<Group>>()
  private readonly faces: Texture[] = []
  private readonly lights: Pool<LightModel['group']>
  private readonly lamps: Record<Lamp, Material>
  private readonly walls = new Map<string, MeshStandardMaterial>()
  private readonly passing = new Group() // lines and marks, made again for each picture
  private readonly labels: Pool<{ element: HTMLElement; visible: boolean }>
  private texts: Label[] = []
  private boards: { post: Group; at: Vector3; size: number; text: Vector3 }[] = [] // the signs in this picture
  private last: Picture | null = null
  private path: VehicleData | null = null
  private zero = { x: 0, y: 0 }
  private size = { width: 0, height: 0 }
  private frame = 0
  private flight: { start: number; from: Vector3[]; to: Vector3[] } | null = null
  private told: Camera3D | null = null
  private objects: Seen[] = []
  private marked: ReadonlyMap<string, string> = new Map() // and how their signals are called

  /** Throws when the browser has no WebGL. */
  constructor(private readonly host: HTMLElement, theme: 'light' | 'dark', view: Camera3D | null, private readonly onView: (view: Camera3D) => void) {
    const c = (this.colors = COLORS[theme])
    const dark = theme === 'dark'
    this.renderer = new WebGLRenderer({ antialias: true, preserveDrawingBuffer: true }) // kept for a video, which reads it later
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.type = PCFShadowMap
    this.renderer.toneMapping = ACESFilmicToneMapping
    this.renderer.toneMappingExposure = dark ? 0.95 : 1
    host.prepend(this.renderer.domElement)
    Object.assign(this.renderer.domElement, { role: 'img', ariaLabel: 'The car and what is around it in 3D' })
    this.renderer.domElement.addEventListener('webglcontextrestored', this.draw)

    // The paint and the windows reflect this room with soft lamps.
    const filter = new PMREMGenerator(this.renderer)
    const room = new RoomEnvironment()
    this.around = this.world.environment = filter.fromScene(room, 0.04).texture
    this.world.environmentIntensity = dark ? 0.35 : 0.42
    room.dispose()
    filter.dispose()

    this.world.fog = new Fog(c.haze, 55, 230)
    this.sky = skyOf(c.sky, c.haze)
    this.world.add(this.sky, new HemisphereLight('#ffffff', dark ? '#3c454e' : '#aeb8c0', dark ? 0.7 : 0.8))
    const sun = new DirectionalLight('#fffaf2', dark ? 1.6 : 2.7)
    sun.position.set(6, 22, 34)
    sun.target.position.set(22, 0, 0)
    sun.castShadow = true
    Object.assign(sun.shadow.camera, { left: -45, right: 45, top: 45, bottom: -45, far: 90 })
    sun.shadow.mapSize.set(4096, 4096)
    sun.shadow.normalBias = 0.03
    sun.shadow.radius = 3
    const ground = new Mesh(new PlaneGeometry(1200, 1200), new MeshStandardMaterial({ color: c.ground, roughness: 1, envMapIntensity: 0.4 }))
    ground.receiveShadow = true
    this.lane = new MeshStandardMaterial({ color: c.lane, roughness: 0.95, side: DoubleSide, map: grain(), envMapIntensity: 0.4, vertexColors: true, transparent: true, depthWrite: false })
    this.arrows = Object.assign(flat(c.arrow), { transparent: true, opacity: 0.75 })
    this.own = car(look(c.own), true)
    this.lit = lampsOf()
    this.own.group.add(...Object.values(this.lit))
    this.looks = { others: look(c.others), people: look(c.people), red: flat(RED), brake: new MeshBasicMaterial({ color: '#ff2718', toneMapped: false }), head: new MeshBasicMaterial({ color: '#fffbe9', toneMapped: false }), turn: new MeshBasicMaterial({ color: '#ff9a0a', toneMapped: false }) }

    const line = (at: number, along: boolean) => band(along ? [{ x: at, y: -200 }, { x: at, y: 200 }] : [{ x: -200, y: at }, { x: 200, y: at }], 0.045, 0.004)
    this.grid.geometry = merged(Array.from({ length: 41 }, (_, i) => (i - 20) * GRID).flatMap((at) => [line(at, true), line(at, false)]))
    this.grid.material = flat(c.grid)
    this.way.material = [flat(c.driven), Object.assign(flat(c.coming), { transparent: true, opacity: dark ? 0.45 : 0.85 })]
    this.grid.frustumCulled = this.way.frustumCulled = false
    this.places.add(this.grid, this.way)
    const rings = new Mesh(merged(RINGS.map((r) => new RingGeometry(r - 0.02 - r * 0.0012, r + 0.02 + r * 0.0012, 96, 1, -0.75, 1.5))), Object.assign(flat(c.rings), { transparent: true, opacity: 0.8 }))
    rings.position.set(FRONT, 0, 0.022)
    this.world.add(sun, sun.target, ground, this.places, rings, this.own.group, this.passing)
    this.shadows = new Pool(() => { const one = contactShadow(); this.world.add(one); return one })

    this.lamps = { red: flat(LAMPS.red), yellow: flat(LAMPS.yellow), green: flat(LAMPS.green) }
    this.lights = new Pool(() => { const one = lightPost(this.looks.others); one.group.userData = one; this.world.add(one.group); return one.group })

    this.labels = new Pool(() => {
      const element = document.createElement('div')
      host.append(element)
      return { element, get visible() { return !element.hidden }, set visible(on: boolean) { element.hidden = !on } }
    })
    this.camera.up.set(0, 0, 1)
    this.controls = new OrbitControls(this.camera, this.renderer.domElement)
    Object.assign(this.controls, { minDistance: 3, maxDistance: 170, maxPolarAngle: 1.55, screenSpacePanning: false, rotateSpeed: 0.7 })
    this.controls.addEventListener('change', this.later)
    this.controls.addEventListener('start', () => { this.flight = null })
    this.controls.addEventListener('end', () => this.tell())
    this.look(view, false)
  }

  private tell() {
    this.told = { from: this.camera.position.toArray(), to: this.controls.target.toArray() }
    this.onView(this.told)
  }

  /** null: from behind. The camera flies there, unless the user does not want things to move. */
  look(view: Camera3D | null, fly = !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    if (view && view === this.told) return // the user turned it to there
    const { from, to } = view ?? CAMERAS.behind.view
    const goal = [new Vector3(...from), new Vector3(...to)]
    this.flight = { start: fly ? performance.now() : -1e9, from: [this.camera.position.clone(), this.controls.target.clone()], to: goal }
    this.later()
  }

  resize(width: number, height: number) {
    if (!width || !height) return
    this.size = { width, height }
    this.renderer.setSize(width, height)
    this.camera.aspect = width / height
    this.camera.updateProjectionMatrix()
    this.draw()
  }

  /** Takes the car of a file in place of the simple one. */
  drive(file: Object3D) {
    this.world.remove(this.own.group)
    this.own = drivingCar(file)
    apart.value = 0
    const { min, max } = new Box3().setFromObject(this.own.group)
    for (const side of ['left', 'right'] as const) this.lit[side].clear() // its own lamps are colored
    for (const x of [this.lit.low_beam, this.lit.high_beam, this.lit.fog_front]) x.position.x = max.x - NOSE
    this.lit.fog_rear.position.x = min.x - BACK
    this.own.group.add(...Object.values(this.lit))
    this.world.add(this.own.group)
    if (this.last) this.show(this.last)
  }

  show(picture: Picture) {
    this.last = picture
    const { path, pose, t, scene, colorOf, marked = new Map() } = picture
    this.marked = marked
    this.objects = scene?.objects ?? []
    if (this.path !== path) {
      this.path = path
      const first = path.x.findIndex((x) => x != null)
      this.zero = first < 0 ? { x: 0, y: 0 } : { x: path.x[first]!, y: path.y[first]! } // the graphics card only has 7 digits
      this.way.geometry.dispose()
      this.way.geometry = band(path.x.map((x, i) => (x == null || path.y[i] == null ? null : { x: x - this.zero.x, y: path.y[i]! - this.zero.y })), 0.22, 0.026)
    }
    const all = Math.max(path.t_ns.length - 1, 0) * 6
    const driven = Math.min(Math.max(drivenAt(path.t_ns, t ?? -1) - 1, 0) * 6, all)
    this.way.geometry.clearGroups()
    this.way.geometry.addGroup(0, driven, 0)
    this.way.geometry.addGroup(driven, all - driven, 1)

    for (const pool of [...this.models.values(), ...this.boxes.values(), ...this.signs.values(), this.lights, this.shadows]) pool.start()
    for (const x of this.passing.children) (x as Mesh).geometry.dispose()
    this.passing.clear()
    this.texts = []
    this.boards = []
    this.places.visible = !!pose
    this.own.group.userData.there = !!pose
    if (pose) {
      const [x, y] = [pose.x - this.zero.x, pose.y - this.zero.y]
      const [cos, sin] = [Math.cos(pose.heading), Math.sin(pose.heading)]
      this.places.rotation.z = -pose.heading
      this.places.position.set(-(x * cos + y * sin), x * sin - y * cos, 0)
      this.grid.position.set(Math.round(pose.x / GRID) * GRID - this.zero.x, Math.round(pose.y / GRID) * GRID - this.zero.y, 0)
      for (const wheel of this.own.front) wheel.rotation.z = pose.wheel
      for (const { place, tyre } of this.own.wheels) for (const x of tyre) recolor(x, pose.slips.includes(`wheel_speed_${place}`) ? this.looks.red : null)
      for (const lamp of this.own.lamps) recolor(lamp, pose.braking ? this.looks.brake : null)
      for (const side of ['left', 'right'] as const) for (const lamp of this.own.turns?.[side] ?? []) {
        if (pose.lamps.includes(side)) recolor(lamp, this.looks.turn)
        else if (!this.own.lamps.includes(lamp)) recolor(lamp, null)
      }
      for (const [name, group] of Object.entries(this.lit)) group.visible = pose.lamps.includes(name as CarLamp)
      openDoors(this.own, pose.open)
      for (const [side, door] of [['left', 'door_fl'], ['right', 'door_fr']] as const) { const mirror = this.lit[side].getObjectByName('mirror'); if (mirror) mirror.visible = !pose.open.includes(door) } // it went away with the door
      for (const lamp of this.own.heads) recolor(lamp, pose.lamps.some((x) => x.endsWith('_beam')) ? this.looks.head : null)
      this.shadow((FRONT + REAR) / 2, 0, 0, FRONT - REAR, 1.8)
      const speed = ownSpeed(pose)
      if (speed) this.texts.push({ at: ROOF, text: speed, more: '', colors: [], own: true }) // the first one, so it always has its place
    }
    if (scene) this.others(scene, colorOf, pose)
    for (const r of RINGS) this.texts.push({ at: new Vector3(FRONT + r * Math.cos(0.62), -r * Math.sin(0.62), 0), text: `${r} m`, more: '', colors: [], ring: true })
    this.later()
  }

  /** The objects at this place in the picture, the closest one first. */
  pick(left: number, top: number): Seen[] {
    const { width, height } = this.size
    if (!width) return []
    const caster = new Raycaster()
    this.camera.updateMatrixWorld()
    caster.setFromCamera(new Vector2((left / width) * 2 - 1, 1 - (top / height) * 2), this.camera)
    return hitsOf(caster.ray, this.objects)
  }

  private others({ lines, groups, mounted, spaces, signs, lights, health }: Scene, colorOf: Picture['colorOf'], pose: Pose | null) {
    const colored = (sensor: string) => colorOf(sensor) ?? this.colors.lines
    const lay = (geometry: BufferGeometry, material: Material) => { const mesh = new Mesh(geometry, material); this.passing.add(mesh); return mesh }
    const pair = (start: '' | 'road_edge_') => {
      const left = lines.find((x) => x.side === `${start}left`)
      const right = left && lines.find((x) => x.side === `${start}right` && x.sensor === left.sensor)
      return right && [left, right] as const
    }
    const surface = pair('road_edge_') ?? pair('')
    if (surface) { // the road between its edges, or only the own lane, with a grain that stays where it is while the car drives
      const both = Array.from({ length: Math.min(surface[0].points.length, surface[1].points.length) }, (_, i) => [surface[0].points[i]!, surface[1].points[i]!] as const)
      const geometry = band(both.map(([a]) => a), 1, 0.012)
      const position = geometry.getAttribute('position')
      for (let i = 1; i < both.length; i++) [both[i - 1]![0], both[i - 1]![1], both[i]![1], both[i - 1]![0], both[i]![1], both[i]![0]].forEach((p, k) => position.setXY((i - 1) * 6 + k, p.x, p.y))
      const [cos, sin] = [Math.cos(pose?.heading ?? 0), Math.sin(pose?.heading ?? 0)]
      const [x0, y0] = [(pose?.x ?? 0) % 3, (pose?.y ?? 0) % 3]
      const uv = Array.from({ length: position.count }, (_, i) => { const [x, y] = [position.getX(i), position.getY(i)]; return [(x0 + x * cos - y * sin) / 3, (y0 + x * sin + y * cos) / 3] }).flat()
      geometry.setAttribute('uv', new Float32BufferAttribute(uv, 2))
      const [left, right] = [fading(surface[0].points), fading(surface[1].points)]
      const seen = both.map(([a, b]) => Math.min(left(a), right(b)))
      const colors = both.slice(1).flatMap((_, i) => [i, i, i + 1, i, i + 1, i + 1].flatMap((k) => [1, 1, 1, seen[k]!]))
      geometry.setAttribute('color', new Float32BufferAttribute(colors, 4))
      const road = lay(geometry, this.lane)
      road.receiveShadow = true
      road.renderOrder = -1 // below the shadows and the lines
    }
    for (const { points, sensor } of spaces) lay(area(points, 0.018), this.flat(colored(sensor), 0.13))
    for (const { points, sensor, dashed, width, edge } of lines) {
      if (edge !== null) { lay(wall(points, 0.16, edge), this.wall(colored(sensor))).castShadow = true; continue }
      lay(softBand(dashed ? dashes(points, pose?.way ?? 0).flatMap((x) => [...x, null]) : points, width, 0.03, fading(points)), this.soft(colored(sensor))).renderOrder = 1
    }
    for (const x of signs) this.sign(x, colorOf)
    for (const x of lights) this.light(x, colorOf)
    for (const { sensor, x, y, z, yaw } of mounted) {
      const s = new Shape()
      s.moveTo(0, 0)
      s.absarc(0, 0, 0.9, -0.45, 0.45)
      s.closePath()
      const mark = lay(new ExtrudeGeometry(s, { depth: 0.03, bevelEnabled: false, curveSegments: 10 }), this.flat(colored(sensor), health.some((h) => h.sensor === sensor && h.problems.length) ? 0.25 : 1)) // not to be trusted now
      mark.position.set(x, y, Math.max(z + AXLE, 0.05))
      mark.rotation.z = yaw
      mark.userData.onCar = true
    }

    for (const group of groups) {
      const { kind, at, heading, scale } = shapeOf(group)
      let pool = this.models.get(kind)
      if (!pool) this.models.set(kind, (pool = new Pool(() => { const one = other(kind, kind === 'person' || kind === 'bike' ? this.looks.people : this.looks.others); this.world.add(one); return one })))
      const model = pool.next()
      model.position.set(at.x, at.y, at.up)
      model.rotation.z = heading
      model.scale.set(...(kind === 'box' ? [at.length, at.width, at.height] as const : scale))
      if (at.up < 0.5) this.shadow(at.x, at.y, heading, at.length, at.width)
      for (const o of group) {
        const frame = this.frameOf(colored(o.sensor), this.marked.has(seenId(o)) ? 'marked' : o.predicted ? 'guess' : o.selected ? 'selected' : '')
        frame.position.set(o.x, o.y, o.up)
        frame.rotation.z = o.heading ?? 0
        frame.scale.set(o.length, o.width, o.height)
      }
      const drives = group.find((o) => o.moves !== null)
      if (drives) { // to where it is in one second
        const start = kind === 'person' ? 0.35 : Math.abs(Math.cos(drives.moves! - heading)) * (at.length / 2) + 0.2
        const pointer = lay(arrow(Math.max(drives.pace!, 0.6)), this.arrows)
        pointer.position.set(at.x + Math.cos(drives.moves!) * start, at.y + Math.sin(drives.moves!) * start, 0.05)
        pointer.rotation.z = drives.moves!
      }
      const near = group[0]!
      const pace = group.find((o) => o.pace !== null)?.pace
      const from = [...new Set(group.flatMap((o) => this.marked.get(seenId(o)) || []))]
      const isMarked = group.some((o) => this.marked.has(seenId(o)))
      this.texts.push({
        at: new Vector3(near.x, near.y, Math.max(...group.map((o) => o.up + o.height)) + 0.2), text: [`${nameOf(group)} ${metres(Math.hypot(near.ahead, near.side))}`, ...from].join(' · '),
        watched: isMarked, more: isMarked ? liveText(near) : [pace != null && `${Math.round(pace * 3.6)} km/h`, group.every((o) => o.predicted) && 'predicted'].filter(Boolean).join(', '), colors: group.flatMap((o) => colorOf(o.sensor) ?? []),
      })
    }
  }

  private post(x: Sign | Light, usual: number): Vector3 | null {
    return x.x === null || x.y === null ? null : new Vector3(x.x, x.y, x.z ?? usual)
  }

  private sign(sign: Sign, colorOf: Picture['colorOf']) {
    const at = this.post(sign, SIGN_UP)
    if (!at) return
    const key = `${sign.kind}|${written(sign.label)}`
    let pool = this.signs.get(key)
    if (!pool) {
      const map = picture(256, (ctx, size) => drawSign(ctx, sign.kind, sign.label, size * 0.49))
      this.faces.push(map)
      const face = new MeshBasicMaterial({ map, transparent: true, alphaTest: 0.4, side: DoubleSide, toneMapped: false })
      pool = new Pool(() => { const one = signPost(face, this.looks.others); this.world.add(one); return one })
      this.signs.set(key, pool)
    }
    const post = pool.next()
    const text = at.clone()
    this.boards.push({ post, at, size: sign.size, text })
    this.texts.push({ at: text, text: [sign.label || sign.name, sign.ahead !== null && metres(sign.ahead)].filter(Boolean).join(' '), more: '', colors: [colorOf(sign.sensor) ?? []].flat() })
  }

  private light(light: Light, colorOf: Picture['colorOf']) {
    const at = this.post(light, LIGHT_UP)
    if (!at) return
    const group = this.lights.next()
    const { pole, lamps } = group.userData as LightModel
    group.position.copy(at)
    pole.scale.z = Math.max(at.z, 0.1)
    for (const lamp of ['red', 'yellow', 'green'] as const) recolor(lamps[lamp], light.lamps.includes(lamp) ? this.lamps[lamp] : null)
    this.texts.push({ at: at.clone().setZ(at.z + 0.65), text: [light.name, light.ahead !== null && metres(light.ahead)].filter(Boolean).join(' '), more: light.flashing ? 'flashing' : '', colors: [colorOf(light.sensor) ?? []].flat() })
  }

  private wall(color: string): MeshStandardMaterial {
    let found = this.walls.get(color)
    if (!found) this.walls.set(color, (found = new MeshStandardMaterial({ color, roughness: 0.8, side: DoubleSide })))
    return found
  }

  private shadow(x: number, y: number, heading: number, length: number, width: number) {
    const one = this.shadows.next()
    one.position.set(x, y, 0.016)
    one.rotation.z = heading
    one.scale.set(length + 0.7, width + 0.7, 1)
  }

  /** The size that a sensor measured, as a box of lines in its color. What it only guesses is pale, and what a function has chosen is bold. */
  private frameOf(color: string, how: '' | 'guess' | 'selected' | 'marked'): Group {
    const key = color + how
    let pool = this.boxes.get(key)
    if (!pool) {
      const line = new LineMaterial({ color, linewidth: how === 'marked' ? 5 : how === 'selected' ? 3.2 : 1.5, fog: true, toneMapped: false, transparent: how === 'guess', opacity: how === 'guess' ? 0.35 : 1 })
      const fill = new MeshBasicMaterial({ color, transparent: true, opacity: how === 'guess' ? 0.02 : how === 'marked' ? 0.3 : how ? 0.12 : 0.06, depthWrite: false, toneMapped: false })
      const [lines, box] = [edges(), new BoxGeometry(1, 1, 1).translate(0, 0, 0.5)]
      pool = new Pool(() => { const one = new Group().add(new LineSegments2(lines, line), new Mesh(box, fill)); this.world.add(one); return one })
      this.boxes.set(key, pool)
    }
    return pool.next()
  }

  private flat(color: string, opacity = 1): MeshBasicMaterial {
    const key = `${color} ${opacity}`
    let found = this.flats.get(key)
    if (!found) this.flats.set(key, (found = Object.assign(flat(color), opacity < 1 && { transparent: true, opacity, depthWrite: false })))
    return found
  }

  private soft(color: string): MeshBasicMaterial {
    let found = this.softs.get(color)
    if (!found) this.softs.set(color, (found = Object.assign(flat(color), { vertexColors: true, transparent: true, depthWrite: false })))
    return found
  }

  private readonly later = () => { this.frame ||= requestAnimationFrame(this.draw) }
  private readonly draw = () => {
    cancelAnimationFrame(this.frame)
    this.frame = 0
    if (this.flight) {
      const { start, from, to } = this.flight
      const part = Math.min((performance.now() - start) / 500, 1)
      const even = part * part * (3 - 2 * part)
      this.camera.position.lerpVectors(from[0]!, to[0]!, even)
      this.controls.target.lerpVectors(from[1]!, to[1]!, even)
      if (part === 1) this.flight = null
      this.controls.update() // asks for the next picture, when it moved
      if (this.flight) this.later()
    }
    const { width, height } = this.size
    if (!width) return
    const within = inside(this.camera.position)
    this.own.group.visible = this.own.group.userData.there === true && !within
    for (const x of this.passing.children) if (x.userData.onCar) x.visible = !within
    this.sky.position.copy(this.camera.position).setZ(0)
    const pixels = height / 2 / Math.tan((this.camera.fov * Math.PI) / 360)
    for (const { post, at, size, text } of this.boards) { // it grows upwards, so that it does not cover the road
      const drawn = signSize(size, this.camera.position.distanceTo(at), pixels)
      post.position.copy(at).setZ(at.z + (drawn - size) / 2)
      const [plate, pole] = [post.getObjectByName('plate')!, post.getObjectByName('pole')!]
      plate.scale.setScalar(drawn)
      plate.position.x = (-0.045 * drawn) / size // stays in front of the pole
      pole.visible = at.z < ABOVE_ROAD
      pole.scale.set(drawn / size, drawn / size, Math.max(post.position.z, 0.1))
      text.copy(post.position).setZ(post.position.z + drawn / 2 + 0.15)
    }
    this.renderer.render(this.world, this.camera)
    this.write(width, height)
  }

  /** The closest ones first. A name that would cover another one is written above it. If there is no place, it is only in the list. */
  private write(width: number, height: number) {
    this.labels.start()
    const taken: { left: number; top: number; width: number }[] = []
    const onScreen = (at: Vector3) => { const p = at.clone().project(this.camera); return { left: ((p.x + 1) / 2) * width, place: ((1 - p.y) / 2) * height, z: p.z } }
    const signs = this.boards.map(({ post, text }) => { // no name may cover them
      const [middle, over] = [onScreen(post.position), onScreen(text)]
      return { ...middle, half: Math.max(middle.place - over.place, 0) }
    }).filter((x) => x.z < 1)
    // An object that somebody watches comes first, and stays inside of the picture, also when that is small.
    for (const { at, text, more, colors, ring, own, watched } of [...this.texts].sort((a, b) => Number(!!b.watched) - Number(!!a.watched))) {
      const point = own ? this.ownPlace(onScreen, width, height) : onScreen(at)
      const { z } = point
      let { left, place } = point
      const wide = ring ? 34 : text.length * 6.6 + (more ? more.length * 6 + 8 : 0) + colors.length * 10 + 18
      if (watched) [left, place] = [Math.max(Math.min(left, width - wide / 2 - 4), wide / 2 + 4), Math.max(Math.min(place, height - 8), 28)]
      const free = (y: number) => !taken.some((x) => Math.abs(x.left - left) < (x.width + wide) / 2 && Math.abs(x.top - y) < (ring ? 14 : 24))
        && !signs.some((x) => Math.abs(x.left - left) < x.half + wide / 2 && y > x.place - x.half + 1 && y - 24 < x.place + x.half)
      const top = (ring ? [0] : watched ? [0, -26, 26] : [0, 13, 26, 52, 78]).map((up) => place - up).find(free) ?? (watched ? place : undefined)
      if (z > 1 || top === undefined || (!watched && (left < wide / 2 || left > width - wide / 2 || top < 24 || top > height - 4))) continue
      taken.push({ left, top, width: wide })
      const { element } = this.labels.next()
      const key = [own ? 'own' : '', text, more, ...colors].join('|')
      if (element.dataset.key !== key) {
        element.dataset.key = key
        element.className = `vehicle-label${ring ? ' ring' : own ? ' own' : ''}`
        const parts = [...colors.map((color) => { const dot = document.createElement('i'); dot.style.background = color; return dot }), document.createElement('b'), document.createElement('span')]
        parts.at(-2)!.textContent = text
        parts.at(-1)!.textContent = more
        element.replaceChildren(...parts)
      }
      element.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px) translate(-50%, -100%)`
    }
  }

  /** On the roof. Above the car when it is so small that this would hide it, and at the bottom when one looks from inside. */
  private ownPlace(onScreen: (at: Vector3) => { left: number; place: number; z: number }, width: number, height: number) {
    if (inside(this.camera.position)) return { left: width / 2, place: height - 14, z: 0 }
    const roof = onScreen(ROOF)
    const corners = CORNERS.map(onScreen)
    const [high, low] = [Math.min(...corners.map((x) => x.place)), Math.max(...corners.map((x) => x.place))]
    // Next to the edge while a part of the car can still be seen
    const left = corners.some((x) => x.z < 1 && x.left > 0 && x.left < width) ? Math.min(Math.max(roof.left, OWN_WIDE), width - OWN_WIDE) : roof.left
    return { left, place: low - high < 110 ? high - 5 : roof.place, z: roof.z }
  }

  dispose() {
    cancelAnimationFrame(this.frame)
    this.controls.dispose()
    this.world.traverse((x) => {
      if (!(x instanceof Mesh)) return
      x.geometry.dispose()
      for (const m of [x.material].flat() as (Material & { map?: Texture | null })[]) { m.map?.dispose(); m.dispose() }
    })
    for (const x of [...Object.values(this.lamps), ...this.walls.values(), ...this.flats.values(), ...this.softs.values(), ...this.faces]) x.dispose()
    this.lane.map?.dispose()
    this.around.dispose()
    this.host.querySelectorAll('.vehicle-label').forEach((x) => x.remove())
    this.renderer.domElement.remove()
    this.renderer.dispose()
    this.renderer.forceContextLoss() // a browser only allows a few of them
  }
}

const SMALL = 0.15 // m, so much beside it counts too
/** The objects that a line of sight meets, in the order in which it meets them. */
export function hitsOf(ray: Ray, objects: Seen[]): Seen[] {
  return objects.flatMap((o) => {
    const toObject = new Matrix4().makeRotationZ(o.heading ?? 0).setPosition(o.x, o.y, o.up).invert()
    const [x, y] = [o.length / 2 + SMALL, o.width / 2 + SMALL]
    const own = ray.clone().applyMatrix4(toObject)
    const met = own.intersectBox(new Box3(new Vector3(-x, -y, 0), new Vector3(x, y, o.height + SMALL)), new Vector3())
    return met ? [{ o, far: met.distanceTo(own.origin) }] : []
  }).sort((a, b) => a.far - b.far).map((x) => x.o)
}

/** From the haze at the horizon to the sky. */
function skyOf(top: string, horizon: string): Mesh {
  const geometry = new SphereGeometry(500, 24, 24).rotateX(Math.PI / 2)
  const [a, b, position] = [new Color(horizon), new Color(top), geometry.getAttribute('position')]
  const colors = Array.from({ length: position.count }, (_, i) => a.clone().lerp(b, Math.min(Math.max(position.getZ(i) / 230, 0), 1) ** 0.8).toArray()).flat()
  geometry.setAttribute('color', new Float32BufferAttribute(colors, 3))
  const mesh = new Mesh(geometry, new MeshBasicMaterial({ vertexColors: true, side: BackSide, fog: false, depthWrite: false, toneMapped: false }))
  mesh.renderOrder = -1
  return mesh
}

function merged(parts: BufferGeometry[]): BufferGeometry {
  const all = mergeGeometries(parts)
  parts.forEach((x) => x.dispose())
  return all
}

/** null: as it was. */
function recolor(mesh: Mesh, material: Material | null) {
  mesh.userData.usual ??= mesh.material
  mesh.material = material ?? (mesh.userData.usual as Material)
}
