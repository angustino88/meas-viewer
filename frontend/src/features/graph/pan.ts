import { type RefObject, useEffect, useRef } from 'react'
import { grab } from './scaling'

const START = 5 // pixels, before the direction is known

/** Which way a drag goes. It keeps this direction, so that moving in time does not shift the curves a little up or down. */
export function directionOf(dx: number, dy: number): { x: boolean; y: boolean } | null {
  const [w, h] = [Math.abs(dx), Math.abs(dy)]
  if (Math.hypot(w, h) < START) return null
  return { x: w * 2 > h, y: h * 2 > w }
}

/** As in CANape: hold the right button over the curves to move the view sideways, up and down, or both. */
export function usePan(area: RefObject<HTMLDivElement | null>, width: number) {
  const latest = useRef(width)
  latest.current = width
  useEffect(() => {
    const element = area.current!
    const inPlot = (e: Event) => (e.target as Element).closest('.u-over')
    const noMenu = (e: Event) => { e.preventDefault(); e.stopPropagation() }

    function down(e: PointerEvent) {
      const lane = e.button === 2 && inPlot(e) ? (e.target as Element).closest<HTMLElement>('.lane') : null
      if (!lane) return
      const height = lane.getBoundingClientRect().height
      let direction: ReturnType<typeof directionOf> = null
      let move: ReturnType<typeof grab> | null = null
      const follow = (m: PointerEvent) => {
        const [dx, dy] = [m.clientX - e.clientX, m.clientY - e.clientY]
        if (!direction) {
          direction = directionOf(dx, dy)
          if (!direction) return
          move = grab(lane.dataset.pane!)
          element.setPointerCapture(e.pointerId)
          element.classList.add('moving')
        }
        move!(direction.x ? dx / latest.current : null, direction.y ? dy / height : null)
      }
      const end = () => {
        element.removeEventListener('pointermove', follow)
        element.removeEventListener('pointerup', end)
        element.removeEventListener('pointercancel', end)
        element.classList.remove('moving')
        if (!direction) return
        // Windows opens the menu when the button is released, wherever the pointer is by then.
        addEventListener('contextmenu', noMenu, true)
        setTimeout(() => removeEventListener('contextmenu', noMenu, true), 50)
      }
      element.addEventListener('pointermove', follow)
      element.addEventListener('pointerup', end)
      element.addEventListener('pointercancel', end)
    }
    const menu = (e: Event) => { if (inPlot(e)) e.preventDefault() }
    element.addEventListener('pointerdown', down)
    element.addEventListener('contextmenu', menu)
    return () => { element.removeEventListener('pointerdown', down); element.removeEventListener('contextmenu', menu) }
  }, [area])
}
