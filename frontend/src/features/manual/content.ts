import sizes from '../../../../docs/manual/pictures/sizes.json'
import source from '../../../../docs/manual/manual.md?raw'
import { readManual } from './manual'

const files = import.meta.glob<string>('../../../../docs/manual/pictures/*.webp', { query: '?url', import: 'default', eager: true })

export const SECTIONS = readManual(source)

/** Its address, and its width and height on the screen. `npm run web` in docs/manual makes the files. */
export function pictureOf(name: string) {
  const [width, height] = (sizes as unknown as Record<string, [number, number] | undefined>)[name] ?? []
  return { src: files[`../../../../docs/manual/pictures/${name}.webp`], width, height }
}
