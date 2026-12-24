import type { Database } from '../../api/types'
import { busOf, CAN } from '../../shared/buses'

const messages = (n: number) => `${n} message${n === 1 ? '' : 's'}`

/** What of the files can describe a channel: of an ARXML file each bus of this kind, and a DBC file for CAN. */
export const choicesFor = (channel: number, databases: Database[]) => databases.flatMap(({ id, filename, message_count, clusters }) => {
  if (!clusters.length) return busOf(channel) === CAN ? [{ id, cluster: '', label: `${filename} (${messages(message_count)})` }] : []
  return clusters.filter((c) => c.bus === busOf(channel)).map((c) => ({ id, cluster: c.name, label: `${filename}: ${c.name} (${messages(c.messages)})` }))
})
