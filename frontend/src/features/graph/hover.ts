import { create } from 'zustand'

export interface Pointer { t: number; x: number; y: number } // time, and position on the screen

interface Hover {
  at: Pointer | null
  id: string | null // the one signal the pointer is on, in the plot or in the legend
}

/** Separate from the workspace, because it changes all the time. */
export const useHover = create<Hover>()(() => ({ at: null, id: null }))
