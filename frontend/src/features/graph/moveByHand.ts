import { type RefObject, useEffect, useRef } from 'react'
import { create } from 'zustand'
import { useWorkspace } from '../workspace/store'

/** The recording whose curves the left button moves in time, instead of zooming, and how far they are from their place during a drag. */
export const useByHand = create<{ recording: string | null; by: number }>()(() => ({ recording: null, by: 0 }))
export const moveByHand = (recording: string | null) => useByHand.setState({ recording, by: 0 })

/** Dragging over the curves moves the recording. Esc gives a drag up, or ends it all. */
export function useMoveByHand(area: RefObject<HTMLDivElement | null>, width: number) {
  const latest = useRef(width)
  latest.current = width
  const on = useByHand((s) => s.recording !== null)
  useEffect(() => {
    const element = area.current!
    if (!on) return
    element.classList.add('by-hand')
    let stop: (() => void) | null = null

    function down(e: PointerEvent) {
      const { view } = useWorkspace.getState()
      if (e.button !== 0 || !view || !(e.target as Element).closest('.u-over')) return
      e.stopPropagation() // no zoom and no selection
      const perPixel = (view.end - view.start) / latest.current
      element.setPointerCapture(e.pointerId)
      const move = (m: PointerEvent) => useByHand.setState({ by: Math.round((m.clientX - e.clientX) * perPixel) })
      const up = () => {
        const { recording, by } = useByHand.getState()
        const at = useWorkspace.getState().compared.find((c) => c.id === recording)
        if (at && by) useWorkspace.getState().shift(at.id, at.offset + by)
        stop!()
      }
      stop = () => {
        element.removeEventListener('pointermove', move)
        element.removeEventListener('pointerup', up)
        element.removeEventListener('pointercancel', stop!)
        useByHand.setState({ by: 0 })
        stop = null
      }
      element.addEventListener('pointermove', move)
      element.addEventListener('pointerup', up)
      element.addEventListener('pointercancel', stop)
    }
    function key(k: KeyboardEvent) {
      if (k.key !== 'Escape') return
      k.stopImmediatePropagation() // it would also deselect the signals
      k.preventDefault()
      if (stop) stop()
      else moveByHand(null)
    }
    element.addEventListener('pointerdown', down, true)
    addEventListener('keydown', key, true)
    return () => {
      stop?.()
      element.classList.remove('by-hand')
      element.removeEventListener('pointerdown', down, true)
      removeEventListener('keydown', key, true)
    }
  }, [area, on])
}
