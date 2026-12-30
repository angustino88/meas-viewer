import { create } from 'zustand'
import type { Change } from '../../api/types'
import type { Form } from './changes'

/** Lists that are not saved yet. They stay while other recordings are open, until the page is closed. */
interface Changing {
  lists: Record<string, Change[]> // by recording
  form: { at: number | null; form: Form } | null // the change that is open. `at` null: a new one
  opens: string | null // the recording whose dialog opens as soon as it is shown
}

export const useChanging = create<Changing>()(() => ({ lists: {}, form: null, opens: null }))

export const setList = (id: string, list: Change[]) => useChanging.setState((s) => ({ lists: { ...s.lists, [id]: list } }))
