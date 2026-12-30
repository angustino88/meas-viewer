import {
  ACESFilmicToneMapping, BackSide, Box3, Color, DirectionalLight, DoubleSide, type Material, Mesh, MeshBasicMaterial, MeshStandardMaterial, type Object3D, PCFShadowMap, PerspectiveCamera, PlaneGeometry, PMREMGenerator, Raycaster, Scene as World,
  ShaderMaterial, SphereGeometry, type Texture, Vector2, Vector3, WebGLRenderer,
} from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { apart, awayOf, glowing, type PartsCar, partsCar } from './carModel'
import type { PartId } from './carParts'
import { contactShadow } from './models3d'

const MIDDLE = new Vector3(1.37, 0, 0.62) // of the car
const SMALL = 0.5 // m. One looks at smaller parts from closer by
const COVERS = new Set<PartId>(['body', 'structure', 'cabin', 'windshield']) // while they are see-through, a click goes to what is behind them
export interface PartsPicture { chosen: PartId[]; far: number; through: boolean } // far: how far it is taken apart, 0 to 1

/** The car alone, in parts. Lines point at the chosen ones. */
export class PartsView {
  private readonly renderer: WebGLRenderer
  private readonly world = new World()
  private readonly camera = new PerspectiveCamera(32, 1, 0.1, 60)
  private readonly controls: OrbitControls
  private readonly around: Texture
  private readonly floor = contactShadow()
  private readonly lines = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  private readonly ghost = new MeshStandardMaterial({ color: '#7d8a96', transparent: true, opacity: 0.1, depthWrite: false, roughness: 0.6 })
  private readonly glow = new Map<Material, Material>()
  private readonly calm = matchMedia('(prefers-reduced-motion: reduce)').matches
  private readonly car: PartsCar
  private readonly ends = new Map<PartId, Vector3[]>()
  private picture: PartsPicture = { chosen: [], far: 0, through: true }
  private size = { width: 0, height: 0 }
  private far = 0 // as it is drawn now
  private frame = 0
  private flight: { start: number; from: Vector3[]; to: Vector3[] } | null = null

  /** Throws when the browser has no WebGL. */
  constructor(private readonly host: HTMLElement, theme: 'light' | 'dark', car: Object3D, private readonly color: string) {
    this.renderer = new WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true }) // kept for a video, which reads it later
    this.renderer.setPixelRatio(Math.min(Math.max(devicePixelRatio, 1.5), 2))
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.type = PCFShadowMap
    this.renderer.shadowMap.autoUpdate = false // only when something has moved
    this.renderer.toneMapping = ACESFilmicToneMapping
    this.renderer.toneMappingExposure = theme === 'dark' ? 1.5 : 1.12
    this.lines.setAttribute('class', 'car-lines')
    this.lines.setAttribute('aria-hidden', 'true')
    host.prepend(this.renderer.domElement, this.lines)
    Object.assign(this.renderer.domElement, { role: 'img', ariaLabel: 'The car in parts' })
    this.renderer.domElement.addEventListener('webglcontextrestored', this.draw)
    this.around = this.world.environment = studio(this.renderer)
    const sun = new DirectionalLight('#ffffff', 1.5)
    sun.position.set(4.4, 3, 9)
    sun.target.position.set(1.4, 0, 0.5)
    sun.castShadow = true
    sun.shadow.mapSize.set(2048, 2048)
    sun.shadow.bias = -0.0006
    sun.shadow.normalBias = 0.012
    Object.assign(sun.shadow.camera, { left: -5, right: 5, top: 5, bottom: -5, near: 1, far: 18 })
    this.car = partsCar(car)
    for (const part of this.car.parts.values()) {
      const several: Vector3[] = []
      part.group.traverse((x) => { if (x.name === 'end') several.push(x.getWorldPosition(new Vector3())) })
      this.ends.set(part.id, several.length ? several : part.id.startsWith('uss_') ? discs(part.meshes) : [part.home])
    }
    this.floor.position.set(MIDDLE.x, 0, 0.006)
    this.floor.scale.set(5.4, 2.6, 1)
    this.world.add(sun, sun.target, this.car.root, this.floor)
    this.camera.up.set(0, 0, 1)
    this.camera.position.set(8, 6, 4)
    this.controls = new OrbitControls(this.camera, this.renderer.domElement)
    Object.assign(this.controls, { minDistance: 0.6, maxDistance: 40, rotateSpeed: 0.7 })
    this.controls.target.copy(MIDDLE)
    this.controls.addEventListener('change', this.later)
    this.controls.addEventListener('start', () => { this.flight = null })
  }

  get there(): ReadonlySet<PartId> { return new Set(this.car.parts.keys()) }

  show(picture: PartsPicture) {
    const before = this.picture
    this.picture = picture
    const pale = picture.through && picture.chosen.length > 0
    const color = new Color(this.color)
    for (const { id, meshes, usual } of this.car.parts.values()) {
      const on = picture.chosen.includes(id)
      meshes.forEach((mesh, i) => {
        const own = usual[i]!
        if (on && !this.glow.has(own)) this.glow.set(own, glowing(own, color))
        mesh.material = on ? this.glow.get(own)! : pale ? this.ghost : own
        mesh.castShadow = (on || !pale) && !own.transparent
        mesh.renderOrder = on ? 0 : 1
      })
    }
    this.renderer.shadowMap.needsUpdate = true
    if (before.chosen.join() !== picture.chosen.join() || (this.size.width && before.far !== picture.far)) this.look()
    this.later()
  }

  /** Flies to the chosen parts, or to where the whole car can be seen. */
  look() {
    const { chosen, far } = this.picture
    const parts = chosen.flatMap((id) => this.car.parts.get(id) ?? [])
    const to = MIDDLE.clone().setZ(MIDDLE.z + far * 0.35)
    let [turn, near] = [0.62, 1]
    if (parts.length) {
      const middle = new Vector3()
      for (const part of parts) middle.add(part.home).addScaledVector(awayOf(part.id), far)
      middle.divideScalar(parts.length)
      turn = Math.atan2(Math.abs(middle.y) > 0.2 ? middle.y * 1.6 : 0.8, (middle.x - MIDDLE.x) * 0.8 || 0.4)
      const small = parts.length === 1 && parts[0]!.size < SMALL
      to.lerp(middle, small ? 0.92 : parts.length === 1 ? 0.55 : 0.3)
      near = small ? 0.34 : parts.length === 1 ? 0.66 : 0.86
    }
    const tag = chosen.length ? Math.min(80 / this.size.height, 0.4) : 0 // the name is above the car, and must not cover it
    const away = ((7.6 + far * 4.6) * Math.max(1, 1.5 / this.camera.aspect) * near) / (1 - tag)
    to.z += tag * away * Math.tan((this.camera.fov / 360) * Math.PI)
    const up = 1.16 // rad from above
    const from = new Vector3(Math.sin(up) * Math.cos(turn), Math.sin(up) * Math.sin(turn), Math.cos(up)).multiplyScalar(away).add(to)
    this.flight = { start: this.calm ? -1e9 : performance.now(), from: [this.camera.position.clone(), this.controls.target.clone()], to: [from, to] }
    this.later()
  }

  resize(width: number, height: number) {
    if (!width || !height) return
    const first = !this.size.width
    this.size = { width, height }
    this.renderer.setSize(width, height)
    this.camera.aspect = width / height
    this.camera.updateProjectionMatrix()
    if (first) { this.far = this.picture.far; this.look(); this.flight!.start = -1e9 }
    this.draw()
  }

  /** The part at this place in the picture. */
  pick(left: number, top: number): PartId | null {
    const { width, height } = this.size
    if (!width) return null
    const caster = new Raycaster()
    this.camera.updateMatrixWorld()
    caster.setFromCamera(new Vector2((left / width) * 2 - 1, 1 - (top / height) * 2), this.camera)
    const owner = new Map([...this.car.parts.values()].flatMap((x) => x.meshes.map((mesh) => [mesh, x.id] as const)))
    const hits = caster.intersectObject(this.car.root, true).map((x) => owner.get(x.object as Mesh)!)
    const pale = this.picture.through && this.picture.chosen.length > 0
    return hits.find((x) => (pale ? !COVERS.has(x) : x !== 'windshield')) ?? hits[0] ?? null
  }

  private readonly later = () => { this.frame ||= requestAnimationFrame(this.draw) }
  private readonly draw = () => {
    cancelAnimationFrame(this.frame)
    this.frame = 0
    const { width, height } = this.size
    if (!width) return
    const step = this.picture.far - this.far
    if (step) {
      this.far = this.calm || Math.abs(step) < 0.004 ? this.picture.far : this.far + step * 0.16
      this.renderer.shadowMap.needsUpdate = true
      if (this.far !== this.picture.far) this.later()
    }
    apart.value = this.far
    for (const part of this.car.parts.values()) part.group.position.copy(awayOf(part.id)).multiplyScalar(this.far)
    if (this.flight) {
      const { start, from, to } = this.flight
      const part = Math.min((performance.now() - start) / 650, 1)
      const even = part * part * (3 - 2 * part)
      const target = from[1]!.clone().lerp(to[1]!, even)
      const [a, b] = [from[0]!.clone().sub(from[1]!), to[0]!.clone().sub(to[1]!)]
      const far = a.length() + (b.length() - a.length()) * even // around the car, and not through it
      const [turnA, turnB] = [Math.atan2(a.y, a.x), Math.atan2(b.y, b.x)]
      const turn = turnA + Math.atan2(Math.sin(turnB - turnA), Math.cos(turnB - turnA)) * even
      const up = Math.acos(a.z / a.length()) * (1 - even) + Math.acos(b.z / b.length()) * even
      this.camera.position.set(Math.sin(up) * Math.cos(turn), Math.sin(up) * Math.sin(turn), Math.cos(up)).multiplyScalar(far).add(target)
      this.controls.target.copy(target)
      if (part === 1) this.flight = null
      this.controls.update() // asks for the next picture, when it moved
      if (this.flight) this.later()
    }
    const floor = this.floor.material as Material
    floor.opacity = 0.6 * (1 - this.far * 0.75) * (this.picture.chosen.length && this.picture.through ? 0.35 : 1)
    this.renderer.render(this.world, this.camera)
    this.point(width, height)
  }

  /** The lines from the name to the parts. As paths, because videos of the page only have those. */
  private point(width: number, height: number) {
    const tag = this.host.querySelector<HTMLElement>('.car-tag')
    const from = tag ? tag.offsetTop + tag.offsetHeight : 0
    const ends = this.picture.chosen.flatMap((id) => {
      const part = this.car.parts.get(id)
      return part ? this.ends.get(id)!.map((x) => x.clone().add(part.group.position).project(this.camera)) : []
    })
    this.lines.setAttribute('viewBox', `0 0 ${width} ${height}`)
    this.lines.innerHTML = ends.filter((x) => x.z < 1).map((x) => {
      const [left, top] = [(((x.x + 1) / 2) * width).toFixed(1), (((1 - x.y) / 2) * height).toFixed(1)]
      return `<path d="M${width / 2} ${from}L${left} ${top}"/><path class="end" d="M${left} ${top}m-5 0a5 5 0 1 0 10 0a5 5 0 1 0 -10 0z"/>`
    }).join('')
  }

  dispose() {
    cancelAnimationFrame(this.frame)
    this.controls.dispose()
    this.car.root.traverse((x) => { if (x instanceof Mesh) x.geometry.dispose() })
    for (const { usual } of this.car.parts.values()) for (const x of usual) x.dispose()
    for (const x of [...this.glow.values(), this.ghost, this.floor.material as Material]) x.dispose()
    this.floor.geometry.dispose()
    this.around.dispose()
    this.lines.remove()
    this.renderer.domElement.remove()
    this.renderer.dispose()
    this.renderer.forceContextLoss() // a browser only allows a few of them
  }
}

/** The middles of the single sensors in one part, from their points. They are at least 10 cm away from each other. */
function discs(meshes: Mesh[]): Vector3[] {
  const found: { box: Box3; at: Vector3 }[] = []
  const v = new Vector3()
  for (const mesh of meshes) {
    const position = mesh.geometry.getAttribute('position')
    mesh.updateWorldMatrix(true, false)
    for (let i = 0; i < position.count; i++) {
      v.fromBufferAttribute(position, i).applyMatrix4(mesh.matrixWorld)
      const near = found.find((x) => x.at.distanceTo(v) < 0.1)
      if (near) near.box.expandByPoint(v)
      else found.push({ box: new Box3(v.clone(), v.clone()), at: v.clone() })
    }
  }
  return found.map((x) => x.box.getCenter(new Vector3()))
}

/** What the paint reflects: long soft lights above a gray room. */
function studio(renderer: WebGLRenderer): Texture {
  const world = new World()
  const room = new Mesh(new SphereGeometry(20, 32, 16), new ShaderMaterial({
    side: BackSide, vertexShader: 'varying vec3 p; void main() { p = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
    fragmentShader: 'varying vec3 p; void main() { float h = normalize(p).z; vec3 c = mix(vec3(.30, .31, .33), vec3(.40, .44, .49), smoothstep(-.05, .25, h)); c = mix(c, vec3(.22, .24, .27), smoothstep(.2, .75, h)); c = mix(c, vec3(.10, .10, .11), smoothstep(-.02, -.3, h)); gl_FragColor = vec4(c, 1.); }',
  }))
  world.add(room)
  for (const [w, h, x, y, z, power] of [[12, 1.6, 0, 3.2, 8, 7], [12, 1.6, 0, -3.2, 8, 7], [10, 1.2, 0, 10, 4, 4], [10, 1.2, 0, -10, 4, 3], [5, 3, 12, 0, 5, 3], [5, 3, -12, 0, 5, 2.4]] as const) {
    const lamp = new Mesh(new PlaneGeometry(w, h), new MeshBasicMaterial({ color: new Color(power, power, power * 1.02), side: DoubleSide }))
    lamp.position.set(x, y, z)
    lamp.lookAt(0, 0, 0)
    world.add(lamp)
  }
  const filter = new PMREMGenerator(renderer)
  const { texture } = filter.fromScene(world, 0.012)
  filter.dispose()
  world.traverse((x) => { if (x instanceof Mesh) { x.geometry.dispose(); (x.material as Material).dispose() } })
  return texture
}
