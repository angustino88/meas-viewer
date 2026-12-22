import { create } from 'zustand'

/** Time under the pointer. Separate from the workspace, because it changes all the time. */
export const useHover = create<{ t: number | null }>()(() => ({ t: null }))
