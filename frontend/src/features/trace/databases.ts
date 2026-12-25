import type { Database, DatabaseBus } from '../../api/types'
import { busOf, CAN } from '../../shared/buses'

const messages = (n: number) => `${n} message${n === 1 ? '' : 's'}`

export const DATABASES = ['dbc', 'arxml', 'kcd', 'sym']
/** What an input for files accepts. Only an ARXML file can describe other buses than CAN. */
export const ACCEPT_DATABASES = DATABASES.map((x) => `.${x}`).join(',')

export interface BusChoice extends DatabaseBus { bus: number; label: string }

/** Everything that one can choose of the files: each bus of an ARXML or KCD file, and a DBC or SYM file as a whole. */
export const busesOf = (databases: Database[]): BusChoice[] => databases.flatMap(({ id, filename, message_count, clusters }) => {
  if (!clusters.length) return [{ id, cluster: '', bus: CAN, label: `${filename} (${messages(message_count)})` }]
  return clusters.map((c) => ({ id, cluster: c.name, bus: c.bus, label: `${filename}: ${c.name} (${messages(c.messages)})` }))
})

/** What of the files can describe a channel. */
export const choicesFor = (channel: number, databases: Database[]) => busesOf(databases).filter((c) => c.bus === busOf(channel))
