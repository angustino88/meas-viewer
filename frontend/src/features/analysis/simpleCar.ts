import { BoxGeometry, BufferAttribute, BufferGeometry, CatmullRomCurve3, CylinderGeometry, Group, type Material, Mesh, MeshBasicMaterial, MeshStandardMaterial, Object3D, SphereGeometry, TorusGeometry, TubeGeometry, Vector3 } from 'three'
import type { Door } from '../../api/types'
import type { PartId } from './carParts'
import { BACK, BASE, box, type Look, NOSE, shellOf, solid, wheel } from './models3d'
import { AXLE } from './surroundings'

type At = [number, number, number]

/** The triangles of a geometry by the part to which they belong. */
function split(geometry: BufferGeometry, partOf: (x: number, y: number, z: number) => PartId): Map<PartId, BufferGeometry> {
  const from = geometry.toNonIndexed()
  const [p, n] = [from.getAttribute('position'), from.getAttribute('normal')]
  const found = new Map<PartId, [number[], number[]]>()
  for (let i = 0; i < p.count; i += 3) {
    const middle = (get: (k: number) => number) => (get(i) + get(i + 1) + get(i + 2)) / 3
    const id = partOf(middle((k) => p.getX(k)), middle((k) => p.getY(k)), middle((k) => p.getZ(k)))
    let one = found.get(id)
    if (!one) found.set(id, (one = [[], []]))
    for (let k = i; k < i + 3; k++) { one[0].push(p.getX(k), p.getY(k), p.getZ(k)); one[1].push(n.getX(k), n.getY(k), n.getZ(k)) }
  }
  return new Map([...found].map(([id, [points, normals]]) => {
    const part = new BufferGeometry()
    part.setAttribute('position', new BufferAttribute(new Float32Array(points), 3))
    part.setAttribute('normal', new BufferAttribute(new Float32Array(normals), 3))
    return [id, part]
  }))
}

/** A simple car with a part for every signal, also for those of an electric car. It is shown when the server has no file with another one. */
export function simpleCar(m: Look): Object3D {
  const car = new Group()
  const metal = (color: string, roughness = 0.45, metalness = 0.8) => new MeshStandardMaterial({ color, roughness, metalness })
  const [steel, cast, copper, orange, cloth, screen, green] = [metal('#8b939a', 0.35), metal('#a6acb1', 0.55), metal('#b06a3a', 0.4), metal('#c8691c', 0.5, 0.1), metal('#4a525a', 0.9, 0), new MeshBasicMaterial({ color: '#5cc9d4' }), metal('#2f6b45', 0.6, 0.1)]
  const add = (id: PartId, ...things: Object3D[]) => {
    let group = car.getObjectByName(id)
    if (!group) { group = new Group(); group.name = id; car.add(group) }
    if (things.length) group.add(...things)
  }
  const round = (radius: number, length: number, material: Material, [x, y, z]: At, along: 'x' | 'y' | 'z' = 'x', small = radius) => {
    const geometry = new CylinderGeometry(small, radius, length, 28)
    if (along === 'x') geometry.rotateZ(-Math.PI / 2)
    if (along === 'z') geometry.rotateX(Math.PI / 2)
    return solid(geometry, material, x, y, z)
  }
  const pipe = (radius: number, material: Material, ...points: At[]) => solid(new TubeGeometry(new CatmullRomCurve3(points.map((p) => new Vector3(...p))), points.length * 8, radius, 12), material)

  // The body, cut into its parts. The insides of its sheets are seen as well.
  const { fixed, doors } = shellOf()
  const inner = new MeshStandardMaterial({ color: '#2b3036', roughness: 0.9, side: 1 })
  const sheet = (id: PartId, geometry: BufferGeometry, material: Material) => add(id, solid(geometry, material), new Mesh(geometry, inner))
  const outside = (x: number, z: number): PartId => (x > 3.36 ? 'bumper_front' : x < -0.72 && z < 0.8 ? 'bumper_rear' : 'body')
  for (const [id, part] of split(fixed.body, (x, _, z) => outside(x, z))) sheet(id, part, m.body)
  for (const [id, part] of split(fixed.dark, (x, _, z) => outside(x, z))) sheet(id, part, m.dark)
  for (const [id, part] of split(fixed.glass, () => 'windshield')) add(id, solid(part, m.glass))
  for (const [id, part] of split(fixed.light, (_, y) => (y > 0 ? 'headlight_l' : 'headlight_r'))) sheet(id, part, m.light)
  for (const [id, part] of split(fixed.lamp, (_, y) => (y > 0 ? 'taillight_l' : 'taillight_r'))) sheet(id, part, m.lamp)
  for (const [door, skins] of Object.entries(doors) as [Door, typeof fixed][]) {
    for (const skin of ['body', 'glass'] as const) if (skins[skin].getAttribute('position').count) { if (skin === 'glass') add(door, solid(skins.glass, m.glass)); else sheet(door, skins.body, m.body) }
  }
  add('bumper_front', box(0.03, 0.92, 0.12, m.dark, NOSE - 0.004, 0, 0.4, 0.014), box(0.02, 0.62, 0.02, m.light, NOSE, 0, 0.55, 0.008))
  add('bumper_rear', box(0.03, 1.15, 0.13, m.dark, BACK + 0.002, 0, 0.42, 0.014))
  add('structure', box(4.1, 1.36, 0.05, m.dark, 1.35, 0, 0.235, 0.02), box(0.05, 1.3, 0.5, m.dark, 2.28, 0, 0.52, 0.02), ...[-1, 1].flatMap((s) => [box(2.0, 0.08, 0.11, steel, 1.32, s * 0.74, 0.28, 0.02), box(1.15, 0.07, 0.1, steel, 2.85, s * 0.45, 0.42, 0.02)]))
  add('subframe', ...[-1, 1].map((s) => box(0.6, 0.06, 0.05, steel, BASE, s * 0.36, 0.25, 0.015)), ...[-0.27, 0.27].map((x) => box(0.06, 0.78, 0.05, steel, BASE + x, 0, 0.25, 0.015)))

  for (const [s, side] of [[1, 'l'], [-1, 'r']] as const) {
    const [front, rear]: [PartId, PartId] = [`door_f${side}`, `door_r${side}`]
    const mirror = solid(new SphereGeometry(1, 18, 12), m.body, 2.02, s * 0.915, 0.97)
    mirror.scale.set(0.07, 0.085, 0.058)
    add(`mirror_${side}`, mirror)
    add(front, box(0.17, 0.02, 0.022, m.rim, 1.2, s * 0.895, 0.8, 0.009))
    add(rear, box(0.17, 0.02, 0.022, m.rim, 0.32, s * 0.895, 0.8, 0.009))
    for (const [axle, x] of [['f', BASE], ['r', 0]] as const) {
      add(`wheel_${axle}${side}`, wheel(m, x, s * 0.775))
      add(`brake_${axle}${side}`, round(0.15, 0.02, steel, [x, s * 0.655, AXLE], 'y'), round(0.07, 0.05, cast, [x, s * 0.65, AXLE], 'y'), box(0.07, 0.07, 0.14, orange, x - 0.125, s * 0.65, AXLE + 0.05, 0.02))
      const spring = Array.from({ length: 61 }, (_, i) => new Vector3(x + 0.06 * Math.cos(i * 0.63), s * 0.56 + 0.06 * Math.sin(i * 0.63), 0.4 + i * 0.0045))
      add(`susp_${axle}${side}`, solid(new TubeGeometry(new CatmullRomCurve3(spring), 160, 0.008, 6), steel), round(0.022, 0.36, m.dark, [x, s * 0.56, 0.52], 'z'), box(0.07, 0.32, 0.035, steel, x, s * 0.47, 0.25, 0.012))
    }
    add(s > 0 ? 'seat_fl' : 'seat_fr', ...seat(1.42, s * 0.36, 0.5))
    add(`corner_f${side}`, ...radar(3.36, s * 0.62, 0.42, s * 0.9))
    add(`corner_r${side}`, ...radar(-0.62, s * 0.6, 0.46, s * 2.3))
  }
  function seat(x: number, y: number, wide: number) {
    const back = box(0.13, wide, 0.56, cloth, x - 0.3, y, 0.88, 0.05)
    back.rotation.y = -0.22
    return [box(0.5, wide, 0.16, cloth, x, y, 0.6, 0.05), back, ...(wide < 1 ? [y] : [y - 0.36, y + 0.36]).map((at) => box(0.09, 0.24, 0.15, cloth, x - 0.4, at, 1.22, 0.04))]
  }
  function radar(x: number, y: number, z: number, turned: number) {
    const all = new Group().add(box(0.03, 0.1, 0.08, m.dark, 0, 0, 0, 0.012), box(0.014, 0.085, 0.066, cast, 0.019, 0, 0, 0.006), box(0.03, 0.035, 0.022, cloth, -0.026, 0, -0.018, 0.006))
    all.position.set(x, y, z)
    all.rotation.z = turned
    return [all]
  }
  add('seat_rear', ...seat(0.5, 0, 1.24))
  add('cabin', ...[-1, 1].map((s) => { const post = box(0.05, 0.03, 0.5, m.dark, 1.0, s * 0.7, 1.1, 0.012); post.rotation.x = s * 0.35; return post }))
  add('dash', box(0.3, 1.36, 0.17, m.dark, 2.05, 0, 0.83, 0.06), box(0.9, 0.24, 0.24, m.dark, 1.55, 0, 0.5, 0.04), box(0.015, 0.26, 0.15, screen, 1.885, -0.02, 0.9, 0.006))
  add('cluster', box(0.05, 0.32, 0.12, m.dark, 1.9, 0.36, 0.945, 0.02), ...[0.29, 0.43].map((y) => round(0.05, 0.008, screen, [1.872, y, 0.945])))
  const rim = solid(new TorusGeometry(0.18, 0.016, 12, 48).rotateY(Math.PI / 2), m.dark, 1.72, 0.36, 0.86)
  rim.rotation.y = 0.4
  add('steering', rim, box(0.05, 0.13, 0.1, m.dark, 1.73, 0.36, 0.855, 0.02), box(0.02, 0.33, 0.025, m.dark, 1.725, 0.36, 0.86, 0.008), pipe(0.02, steel, [1.75, 0.36, 0.85], [2.1, 0.36, 0.7], [2.45, 0.34, 0.36]), round(0.026, 1.0, cast, [2.5, 0, 0.34], 'y'))
  const pedal = (y: number, wide: number) => [box(0.02, wide, 0.07, m.dark, 2.12, y, 0.42, 0.008), pipe(0.009, steel, [2.13, y, 0.43], [2.17, y, 0.58], [2.24, y, 0.72])]
  add('pedals', ...pedal(0.36, 0.09))
  add('accelerator', ...pedal(0.25, 0.05))
  add('parkbrake', ...pedal(0.58, 0.06))
  add('brake_unit', round(0.12, 0.09, m.dark, [2.36, 0.36, 0.73]), round(0.03, 0.16, cast, [2.47, 0.36, 0.73]), box(0.12, 0.08, 0.06, m.light, 2.47, 0.36, 0.79, 0.02))

  add('engine', box(0.34, 0.5, 0.32, cast, 2.88, -0.12, 0.5, 0.03), box(0.3, 0.52, 0.1, m.dark, 2.86, -0.12, 0.72, 0.03), ...[-0.3, -0.18, -0.06, 0.06].map((y) => round(0.026, 0.05, steel, [2.86, y, 0.785], 'z')), round(0.075, 0.03, steel, [2.88, -0.395, 0.42], 'y'), ...[-0.3, -0.18, -0.06, 0.06].map((y) => pipe(0.022, copper, [3.04, y, 0.62], [3.11, y, 0.56], [3.1, -0.1, 0.42])))
  add('alternator', round(0.065, 0.13, cast, [3.1, -0.33, 0.52], 'y'), round(0.03, 0.03, steel, [3.1, -0.41, 0.52], 'y'))
  add('gearbox', round(0.17, 0.12, cast, [2.86, 0.2, 0.44], 'y'), round(0.17, 0.2, cast, [2.86, 0.36, 0.44], 'y', 0.11), round(0.02, 1.05, steel, [2.74, 0, 0.33], 'y'))
  add('mounts', box(0.12, 0.06, 0.08, m.dark, 2.88, -0.44, 0.6, 0.02), box(0.12, 0.06, 0.08, m.dark, 2.84, 0.49, 0.56, 0.02))
  add('cooling', box(0.035, 0.7, 0.42, steel, 3.34, 0, 0.47, 0.01), box(0.05, 0.74, 0.03, m.dark, 3.34, 0, 0.69, 0.01), box(0.05, 0.74, 0.03, m.dark, 3.34, 0, 0.25, 0.01), solid(new TorusGeometry(0.17, 0.014, 10, 40).rotateY(Math.PI / 2), m.dark, 3.29, 0, 0.47), ...Array.from({ length: 7 }, (_, i) => { const blade = solid(new BoxGeometry(0.008, 0.05, 0.14).translate(0, 0, 0.09), m.dark, 3.285, 0, 0.47); blade.rotation.x = (i / 7) * 2 * Math.PI; return blade }))
  add('battery12', box(0.17, 0.24, 0.18, m.dark, 3.06, 0.44, 0.62, 0.012), ...[-0.07, 0.07].map((y) => round(0.012, 0.03, y > 0 ? orange : steel, [3.1, 0.44 + y, 0.72], 'z')))
  add('esp', box(0.1, 0.1, 0.09, cast, 2.56, -0.46, 0.6, 0.008), box(0.05, 0.12, 0.1, m.dark, 2.635, -0.46, 0.6, 0.01), round(0.032, 0.08, steel, [2.47, -0.46, 0.6]), ...[-0.03, -0.01, 0.01, 0.03].map((y) => pipe(0.004, steel, [2.55, -0.46 + y, 0.64], [2.55, -0.46 + y, 0.7], [2.45, -0.46 + y, 0.73])))
  add('hv_battery', box(1.35, 1.0, 0.1, cast, 1.45, 0, 0.3, 0.02), ...Array.from({ length: 6 }, (_, i) => box(0.18, 0.94, 0.03, m.dark, 0.88 + i * 0.225, 0, 0.36, 0.01)), box(0.12, 0.2, 0.06, orange, 0.73, 0.2, 0.34, 0.015))
  add('motor', round(0.13, 0.26, cast, [0.0, 0, 0.36], 'y'), round(0.1, 0.05, m.dark, [0.0, 0.155, 0.36], 'y'), box(0.2, 0.2, 0.07, orange, 0.0, 0, 0.51, 0.02), round(0.018, 1.0, steel, [0.0, 0, 0.32], 'y'))
  add('tank', box(0.42, 0.95, 0.17, m.dark, 0.46, 0, 0.36, 0.05), pipe(0.02, m.dark, [0.4, -0.45, 0.42], [0.2, -0.66, 0.6], [0.05, -0.78, 0.78]))
  add('exhaust', pipe(0.024, steel, [3.08, -0.1, 0.4], [2.75, -0.1, 0.25], [2.1, -0.2, 0.22], [0.9, -0.24, 0.22], [0.3, -0.5, 0.24], [-0.35, -0.5, 0.26], [-0.78, -0.5, 0.27]), round(0.06, 0.26, steel, [2.1, -0.2, 0.22]), box(0.32, 0.22, 0.13, steel, -0.5, -0.45, 0.3, 0.05))

  add('radar', ...radar(3.6, 0, 0.4, 0))
  add('camera', box(0.07, 0.09, 0.045, m.dark, 1.72, 0, 1.31, 0.014), round(0.014, 0.02, m.glass, [1.76, 0, 1.31]))
  // Six in each bumper, as round discs on its surface
  for (const [id, x, z] of [['uss_front', NOSE - 0.005, 0.5], ['uss_rear', BACK + 0.005, 0.56]] as const) {
    const ahead = Math.sign(x)
    for (const [y, back, turned] of [[0.2, 0, 0], [0.46, 0.015, 0.1], [0.72, 0.2, 1.05]] as const) for (const s of [-1, 1]) {
      const one = new Group().add(round(0.017, 0.02, cloth, [0, 0, 0]), round(0.012, 0.022, steel, [0.002, 0, 0]))
      one.name = 'end' // a line points at each of them
      one.position.set(x - ahead * back, s * y, z)
      one.rotation.z = ahead > 0 ? s * turned : Math.PI - s * turned
      add(id, one)
    }
  }
  add('adas', box(0.16, 0.22, 0.035, cast, -0.3, 0.36, 0.66, 0.008), ...Array.from({ length: 7 }, (_, i) => box(0.14, 0.008, 0.016, cast, -0.3, 0.27 + i * 0.03, 0.684, 0.003)), box(0.03, 0.12, 0.024, green, -0.205, 0.36, 0.66, 0.005))
  add('gps', solid(new BoxGeometry(0.13, 0.035, 0.05).translate(0, 0, 0.02), m.dark, 0.35, 0, 1.4))
  return car
}
