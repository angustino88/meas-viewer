import { expect, it } from 'vitest'
import { COLORS } from './features/assistant/reportLook'
import css from './styles.css?raw'

const colorsOf = (selector: string) => {
  const from = css.indexOf(selector)
  return Object.fromEntries([...css.slice(from, css.indexOf('\n}', from)).matchAll(/--([\w-]+):\s*(#[0-9a-f]{6})/g)].map((m) => [m[1], m[2]]))
}
const light = colorsOf(':root {')
/** As color-mix in styles.css, for the marked line of the source code */
const mixed = (a: string, b: string, part: number) => `#${[1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * part + parseInt(b.slice(i, i + 2), 16) * (1 - part)).toString(16).padStart(2, '0')).join('')}`
const withMarked = (x: Record<string, string | undefined>) => ({ ...x, marked: mixed(x['on-soft']!, x.plot!, Number(/--marked: color-mix\(in srgb, var\(--on-soft\) (\d+)%/.exec(css)![1]) / 100) }) as Record<string, string>
const themes: Record<string, Record<string, string>> = { light: withMarked(light), dark: withMarked({ ...light, ...colorsOf(":root[data-theme='dark']") }) }

const luminance = (color: string) => [1, 3, 5]
  .map((i) => parseInt(color.slice(i, i + 2), 16) / 255)
  .map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4))
  .reduce((sum, x, i) => sum + x * [0.2126, 0.7152, 0.0722][i]!, 0)

/** As in WCAG 2.2, from 1 to 21. */
const contrast = (a: string, b: string) => {
  const [x, y] = [luminance(a), luminance(b)]
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
}

const SERIES = [1, 2, 3, 4, 5, 6, 7, 8].map((n) => `series-${n}`)
const PEOPLE = [1, 2, 3, 4, 5, 6].map((n) => `person-${n}`)
const FOLDERS = ['grey', 'red', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink'].map((x) => `folder-${x}`)
const TYPES = ['grey', 'red', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink'].map((x) => `type-${x}`)
const SOURCES = ['recording', 'team', 'others', 'code'].map((x) => `from-${x}`)
/** [color, on what] */
const TEXT: [string, string][] = [
  ...['text', 'text-2'].flatMap((x) => ['plot', 'chrome', 'raised', 'page', 'select'].map((on): [string, string] => [x, on])),
  ...['good', 'warning', 'critical', 'on-text'].flatMap((x) => ['plot', 'chrome'].map((on): [string, string] => [x, on])),
  ['on-on', 'on-hover'], ['member', 'plot'], ['member', 'chrome'],
  ['on-on', 'on'], ...['text', 'text-2', 'on-text', 'good'].map((x): [string, string] => [x, 'on-soft']), ['on-live', 'live'], ['on-strong', 'strong'], ['on-good', 'good'],
  ['good', 'good-soft'], ['warning', 'warning-soft'], ['critical', 'critical-soft'], ['critical', 'warning-soft'],
  ...PEOPLE.map((x): [string, string] => ['on-person', x]),
  ...['state-new', 'state-planned', 'state-declined', 'on-text'].map((x): [string, string] => ['on-state', x]),
  ...['feature', 'improvement', 'support'].map((x): [string, string] => [`kind-${x}`, `kind-${x}-soft`]),
  ...SOURCES.map((x): [string, string] => ['text', `${x}-soft`]),
  ...SERIES.map((x): [string, string] => [`${x}-text`, 'plot']),
  ...[1, 2, 3, 4, 6, 7].map((n): [string, string] => [`series-${n}-text`, 'marked']), ['text-2', 'marked'], ['text', 'warning-soft'], ['plot', 'warning'], ...TYPES.map((x): [string, string] => ['on-type', x]), // the source code
]
const SHAPES: [string, string][] = [
  ...SOURCES.flatMap((x) => ['plot', 'raised', `${x}-soft`].map((on): [string, string] => [x, on])), ...SOURCES.map((x): [string, string] => ['plot', x]), // the assistant
  ...['on', 'edge', 'focus'].flatMap((x) => ['plot', 'chrome'].map((on): [string, string] => [x, on])),
  ...['state-new', 'state-planned', 'state-declined', 'on-text', 'good'].map((x): [string, string] => [x, 'raised']), // the columns of the board
  ['live', 'page'], ['live', 'chrome'], ...[...PEOPLE, ...SERIES, ...FOLDERS].map((x): [string, string] => [x, 'plot']), ...FOLDERS.map((x): [string, string] => [x, 'chrome']),
  ...[...TYPES, 'tree-folder-edge'].flatMap((x) => ['plot', 'on-soft', 'select'].map((on): [string, string] => [x, on])), // the tree of the source code
]

it.each(Object.entries(themes))('has colors that can be read in the %s theme', (_, colors) => {
  const weak = (pairs: [string, string][], least: number) => pairs
    .map(([a, b]) => ({ pair: `${a} on ${b}`, value: contrast(colors[a] ?? '', colors[b] ?? '') }))
    .filter((x) => !(x.value >= least)) // also when a color is not there
    .map((x) => `${x.pair}: ${x.value.toFixed(2)}`)
  expect(weak(TEXT, 4.5)).toEqual([])
  expect(weak(SHAPES, 3)).toEqual([])
})

it('has the same colors in the report of the assistant, which is a file of its own', () => {
  expect(light).toMatchObject(COLORS)
})
