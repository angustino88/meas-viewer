import { Box3, type BufferGeometry, type Color, Group, type Material, Mesh, type MeshPhysicalMaterial, type Object3D, TextureLoader, Vector3 } from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { api } from '../../api/client'
import type { Door } from '../../api/types'
import { CAR_PARTS, type PartId, PART_IDS } from './carParts'
import { type CarModel, HINGES } from './models3d'

/** A car in parts: x ahead, y to the left, z up, in metres. The middle of the rear axle is above 0. */
export interface CarPart { id: PartId; group: Group; home: Vector3; size: number; meshes: Mesh[]; usual: Material[] }
export interface PartsCar { root: Group; parts: Map<PartId, CarPart> }

/** From groups that are called like the parts. Everything else belongs to the body. */
export function partsCar(from: Object3D): PartsCar {
  const root = new Group()
  const parts: PartsCar['parts'] = new Map()
  from.updateMatrixWorld(true)
  const found = PART_IDS.map((id) => [id, from.getObjectByName(id)] as const) // before anything is taken out
  const add = (id: PartId, inside: Object3D) => {
    const group = new Group()
    group.name = id
    root.add(group)
    const matrix = inside.matrixWorld.clone()
    inside.removeFromParent()
    group.add(inside)
    matrix.decompose(inside.position, inside.quaternion, inside.scale)
    const meshes: Mesh[] = []
    group.traverse((x) => { if (x instanceof Mesh) meshes.push(x) })
    if (!meshes.length) return group.removeFromParent()
    const box = new Box3().setFromObject(group)
    parts.set(id, { id, group, meshes, home: box.getCenter(new Vector3()), size: box.getSize(new Vector3()).length(), usual: meshes.map((x) => x.material as Material) })
  }
  for (const [id, node] of found) if (node && id !== 'body') add(id, node)
  let left = false
  from.traverse((x) => { left ||= x instanceof Mesh })
  if (left) add('body', from)
  return { root, parts }
}

/** How far the car is taken apart, 0 to 1. It mixes the shades of the file: of the parts in the car, and of each one alone. */
export const apart = { value: 0 }

/**
 * What a file can say besides the usual things of glTF, all of it optional. _SHADE of a point: how dark it is there, for the
 * front (x, y) and the back (z, w) of a face, in the whole car and in the part alone. With a material: `shine` for its reflections,
 * `above` for paint that covers what lies in the same place, `rim` for a black edge of a window where its shade is above 0.5.
 */
function dress(m: Material, shaded: boolean, glow?: Color) {
  const [clear, rim] = [m.transparent, !!m.userData.rim && shaded]
  m.onBeforeCompile = (shader) => {
    shader.uniforms.apart = apart
    if (glow) shader.uniforms.glow = { value: glow }
    if (shaded) shader.vertexShader = `attribute vec4 _shade; varying vec4 vShade;\n${shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvShade = _shade;')}`
    let text = `varying vec4 vShade; uniform float apart; uniform vec3 glow;\n${shader.fragmentShader}`
    if (shaded && !clear) text = text.replace('#include <aomap_fragment>', `#include <aomap_fragment>
      { vec2 q = gl_FrontFacing ? vShade.xy : vShade.zw; float open = mix(.13, 1., pow(1. - ${glow ? 'q.y' : 'mix(q.x, q.y, apart)'}, 1.1)); reflectedLight.indirectDiffuse *= open; reflectedLight.directDiffuse *= mix(.35, 1., open);
        float shine = clamp(open * 1.35 - .08, .03, 1.); reflectedLight.indirectSpecular *= shine; reflectedLight.directSpecular *= shine;
        #ifdef USE_CLEARCOAT
          clearcoatSpecularIndirect *= shine; clearcoatSpecularDirect *= shine;
        #endif
      }`)
    const end = [
      clear && 'diffuseColor.a = min(1., diffuseColor.a + dot(totalSpecular, vec3(.33)) * .75);', // reflections are also seen on clear glass
      rim && 'float rim = 1. - smoothstep(.52, .6, vShade.x); outgoingLight = mix(outgoingLight, totalSpecular * .6 + vec3(.003), rim); diffuseColor.a = max(diffuseColor.a, rim);',
      glow && 'float pale = dot(outgoingLight, vec3(.3, .6, .1)); outgoingLight = mix(outgoingLight, glow * (.3 + pale), .7 * smoothstep(.22, .7, pale));',
      glow && 'float ring = pow(1. - abs(dot(normalize(normal), normalize(vViewPosition))), 1.6); outgoingLight = mix(outgoingLight, outgoingLight * .75 + glow * .34, .55) + glow * ring * 1.5;',
    ]
    shader.fragmentShader = text.replace('#include <opaque_fragment>', `${end.filter(Boolean).join('\n')}\n#include <opaque_fragment>`)
  }
  m.customProgramCacheKey = () => `car ${shaded} ${clear} ${rim} ${!!glow}`
  return m
}
/** The same material in this color, for a part that was chosen. */
export const glowing = (usual: Material, color: Color) => dress(usual.clone(), !!usual.userData.shaded, color)

let asked: Promise<Object3D | null> | null = null
/** The car of the file on the server, a new one each time with the same points. null: there is no file. It is only loaded once. */
export async function carFile(progress?: (part: number) => void): Promise<Object3D | null> {
  asked ??= load(progress).catch((error) => { asked = null; throw error })
  return (await asked)?.clone(true) ?? null
}
async function load(progress?: (part: number) => void): Promise<Object3D | null> {
  const bytes = await api.carModel(progress)
  if (!bytes) return null
  let file = new Blob([bytes])
  const [a, b] = new Uint8Array(bytes)
  if (a === 0x1f && b === 0x8b) file = await new Response(file.stream().pipeThrough(new DecompressionStream('gzip'))).blob()
  const loader = new GLTFLoader()
  // The usual loader for pictures reads them with fetch(), which the Content-Security-Policy does not allow for the pictures in a file.
  loader.register((parser) => { parser.textureLoader = new TextureLoader(parser.options.manager); return { name: 'pictures' } })
  const { scene } = await loader.parseAsync(await file.arrayBuffer(), '')
  const plain = new Set<Material>()
  const all = new Map<Material, Mesh[]>()
  scene.traverse((x) => {
    if (!(x instanceof Mesh)) return
    const m = x.material as Material
    x.castShadow = !m.transparent
    x.receiveShadow = true
    all.set(m, [...(all.get(m) ?? []), x])
    if (!(x.geometry as BufferGeometry).hasAttribute('_shade')) plain.add(m)
  })
  for (const m of all.keys()) {
    const { shine, above } = m.userData as { shine?: number; above?: boolean }
    if (typeof shine === 'number') (m as MeshPhysicalMaterial).envMapIntensity = shine
    if (above) Object.assign(m, { polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -4 })
    m.userData.shaded = !plain.has(m)
    if (m.transparent) m.depthWrite = false
    dress(m, !plain.has(m))
  }
  return scene
}

/** Only seen when something is open. A car has very many of them, and they would have to be drawn while it drives. */
const HIDDEN: PartId[] = ['engine', 'alternator', 'gearbox', 'mounts', 'battery12', 'motor', 'hv_battery', 'brake_unit', 'esp', 'adas', 'pedals', 'accelerator', 'parkbrake', 'corner_fl', 'corner_fr', 'corner_rl', 'corner_rr']

/** The car of a file for the road: its wheels turn, its doors open, and its lamps can be switched on. */
export function drivingCar(file: Object3D): CarModel {
  const { root: group, parts } = partsCar(file)
  const model: CarModel = { group, front: [], wheels: [], lamps: [], heads: [], turns: { left: [], right: [] }, doors: {}, inside: new Group() }
  const named = (id: PartId, name: RegExp) => { const all = parts.get(id)?.meshes ?? []; const some = all.filter((x) => name.test((x.material as Material).name)); return some.length ? some : all }
  /** Turns these parts around this place. */
  const pivot = (at: Vector3, ids: PartId[]) => {
    const one = new Group()
    one.position.copy(at)
    group.add(one)
    for (const id of ids) { const part = parts.get(id); if (part) { one.add(part.group); part.group.position.sub(at) } }
    return one
  }
  for (const place of ['fl', 'fr', 'rl', 'rr'] as const) {
    const wheel = parts.get(`wheel_${place}`)
    if (!wheel) continue
    model.wheels.push({ place, tyre: named(`wheel_${place}`, /rubber|sidewall|tyre|tire/i) })
    if (place.startsWith('f')) model.front.push(pivot(wheel.home, [`wheel_${place}`, `brake_${place}`]))
  }
  for (const [side, s] of [['left', 'l'], ['right', 'r']] as const) {
    model.heads.push(...named(`headlight_${s}`, /bulb/i))
    model.lamps.push(...(parts.get(`taillight_${s}`)?.meshes ?? []))
    model.turns![side].push(...named(`headlight_${s}`, /amber/i), ...(parts.get(`taillight_${s}`)?.meshes ?? []))
  }
  model.lamps.push(...(parts.get('trunk')?.meshes ?? []).filter((x) => /redlens|lamp/i.test((x.material as Material).name)))
  for (const name of Object.keys(HINGES) as Door[]) {
    const door = parts.get(name)
    if (!door) continue
    const { min, max } = new Box3().setFromObject(door.group)
    const side = Math.sign(door.home.y)
    const at = name === 'hood' ? new Vector3(min.x, 0, max.z) : name === 'trunk' ? new Vector3(max.x, 0, max.z) : new Vector3(max.x, side > 0 ? max.y : min.y, 0)
    model.doors[name] = pivot(at, name === 'door_fl' ? [name, 'mirror_l'] : name === 'door_fr' ? [name, 'mirror_r'] : [name])
  }
  for (const id of HIDDEN) { const part = parts.get(id); if (part) model.inside.add(part.group) }
  model.inside.visible = false
  group.add(model.inside)
  return model
}
export const awayOf = (id: PartId) => new Vector3(...CAR_PARTS[id].away)
