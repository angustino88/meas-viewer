import { create } from 'zustand'

export interface Hover { t: number; x: number; y: number } // time, and position on the screen

/** Where the pointer is. Separate from the workspace, because it changes all the time. */
export const useHover = create<{ at: Hover | null }>()(() => ({ at: null }))
