import { download } from '../../shared/download'
import { csvText } from '../analysis/busTable'

export const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })
export const save = (name: string, rows: Parameters<typeof csvText>[0]) => download(new Blob([csvText(rows)], { type: 'text/csv' }), `${name}_${new Date().toISOString().slice(0, 10)}.csv`)
