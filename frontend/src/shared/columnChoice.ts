import { create } from 'zustand'
import { onSetting, readSetting, saveSetting, type SettingKey } from './settings'

export interface ChoosableColumn {
  name: string // in the menu
  about?: string
  usual?: true // shown until the user chooses something else
  always?: true
}

/** The columns of a table that the user wants to see, in every recording. They keep the order of `columns`. */
export function columnChoice<K extends string>(saved: SettingKey, columns: Record<K, ChoosableColumn>) {
  const all = Object.keys(columns) as K[]
  const usual = all.filter((key) => columns[key].usual)
  const read = (keys: unknown): K[] => (Array.isArray(keys) ? all.filter((key) => columns[key].always || keys.includes(key)) : usual)
  const use = create<{ shown: K[] }>()(() => ({ shown: read(readSetting(saved)) }))
  onSetting(saved, () => use.setState({ shown: read(readSetting(saved)) }))
  const set = (keys: K[]) => {
    const shown = read(keys)
    use.setState({ shown })
    saveSetting(saved, shown)
  }
  return { columns, usual, read, use, set }
}
export type ColumnChoice<K extends string> = ReturnType<typeof columnChoice<K>>
