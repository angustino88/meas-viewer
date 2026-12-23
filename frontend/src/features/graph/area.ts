import { type RefObject, useEffect, useRef } from 'react'
import { type AxisMode, useWorkspace } from '../workspace/store'
import { zoomTo } from './scaling'

interface Point { x: number; y: number }
export interface LaneBox { id: string; top: number; bottom: number }
/** The area to zoom to. `x` and `y` are parts of the graph, or of the lane `pane`. null: does not change. */
export interface Area { left: number; right: number; top: number; bottom: number; pane: string; x: [number, number] | null; y: [number, number] | null }

const LEAST = 4 // pixels, below it is a click
const FLAT = 24 // a flatter rectangle is meant for the time only, a narrower one for the height only
const BESIDE = 16 // so far the pointer can slip into the next lane

/**
 * What a drag from one point to another means. Inside one lane it is a rectangle. Over several lanes it is a time
 * range for all of them, because every lane has its own Y axes. All values are pixels, 0 is the start of the time axis.
 */
export function areaOf(mode: AxisMode, from: Point, to: Point, width: number, lanes: LaneBox[]): Area | null {
  const own = lanes.find((l) => from.y >= l.top && from.y < l.bottom)
  if (!own || width <= 0) return null
  const [left, right] = [from.x, to.x].map((x) => Math.min(Math.max(x, 0), width)).sort((a, b) => a - b) as [number, number]
  const [top, bottom] = [from.y, to.y].sort((a, b) => a - b) as [number, number]
  const [w, h] = [right - left, bottom - top]
  const x = mode !== 'y' && w >= LEAST && (mode === 'x' || w >= FLAT || w >= h)
  const crossed = x ? lanes.filter((l) => l === own || Math.min(bottom, l.bottom) - Math.max(top, l.top) > BESIDE) : [own]
  const [y1, y2] = [Math.max(top, own.top), Math.min(bottom, own.bottom)]
  const y = mode !== 'x' && crossed.length === 1 && y2 - y1 >= LEAST && (mode === 'y' || h >= FLAT || h > w)
  if (!x && !y) return null
  const height = own.bottom - own.top
  return {
    left: x ? left : 0, right: x ? right : width,
    top: y ? y1 : Math.min(...crossed.map((l) => l.top)), bottom: y ? y2 : Math.max(...crossed.map((l) => l.bottom)),
    pane: own.id, x: x ? [left / width, right / width] : null, y: y ? [(y1 - own.top) / height, (y2 - own.top) / height] : null,
  }
}

/** Drawing an area over the curves zooms to it. Esc gives it up. */
export function useAreaZoom(area: RefObject<HTMLDivElement | null>, left: number, width: number) {
  const geometry = useRef({ left, width })
  geometry.current = { left, width }
  useEffect(() => {
    const element = area.current!
    function down(e: PointerEvent) {
      if (e.button !== 0 || e.shiftKey || !(e.target as Element).closest('.u-over')) return
      const frame = document.createElement('div')
      frame.className = 'zoom-area'
      let found: Area | null = null
      const point = (m: PointerEvent): Point => ({ x: m.clientX - element.getBoundingClientRect().left - geometry.current.left, y: m.clientY })
      const from = point(e)

      function move(m: PointerEvent) {
        if (!frame.isConnected) {
          if (Math.hypot(m.clientX - e.clientX, m.clientY - e.clientY) < LEAST) return
          element.setPointerCapture(e.pointerId) // from here on it is no click, and the box with the sample goes away
          element.parentElement!.append(frame)
        }
        const box = element.getBoundingClientRect()
        const lanes = [...element.querySelectorAll<HTMLElement>('.lane:not(.rest)')].map((lane): LaneBox => {
          const { top, bottom } = lane.getBoundingClientRect()
          return { id: lane.dataset.pane!, top, bottom }
        })
        found = areaOf(useWorkspace.getState().axisMode, from, point(m), geometry.current.width, lanes)
        frame.hidden = !found
        if (!found) return
        const top = Math.max(found.top, box.top) // a lane can reach out of the visible part
        const base = element.parentElement!.getBoundingClientRect().top
        Object.assign(frame.style, {
          left: `${geometry.current.left + found.left}px`, width: `${found.right - found.left}px`,
          top: `${top - base}px`, height: `${Math.min(found.bottom, box.bottom) - top}px`,
        })
      }
      function stop() {
        frame.remove()
        element.removeEventListener('pointermove', move)
        element.removeEventListener('pointerup', up)
        element.removeEventListener('pointercancel', stop)
        removeEventListener('keydown', key, true)
      }
      function up() {
        const { view } = useWorkspace.getState()
        const drawn = frame.isConnected
        stop()
        if (!drawn || !found || !view) return
        const at = (part: number) => view.start + part * (view.end - view.start)
        zoomTo(found.pane, found.x && { start: at(found.x[0]), end: at(found.x[1]) }, found.y)
      }
      function key(k: KeyboardEvent) {
        if (k.key !== 'Escape' || !frame.isConnected) return
        k.stopImmediatePropagation() // it would also deselect the signals
        k.preventDefault()
        stop()
      }
      element.addEventListener('pointermove', move)
      element.addEventListener('pointerup', up)
      element.addEventListener('pointercancel', stop)
      addEventListener('keydown', key, true)
    }
    element.addEventListener('pointerdown', down)
    return () => element.removeEventListener('pointerdown', down)
  }, [area])
}
