type Color = 'grey' | 'red' | 'orange' | 'yellow' | 'green' | 'blue' | 'purple' | 'pink'
interface Kind { mark: string; color: Color }

/** The letters say the same as the color, for people who do not see it. Files with the same task have the same color. */
const KINDS: [names: string, mark: string, color: Color][] = [
  ['c', 'C', 'blue'], ['cc cpp cxx', 'C+', 'pink'],
  ['h', 'H', 'purple'], ['hh hpp hxx', 'H+', 'purple'], ['inc inl', 'I', 'purple'],
  ['s asm', 'S', 'orange'], ['py', 'PY', 'orange'], ['m', 'M', 'orange'], ['rs', 'RS', 'orange'], ['java', 'J', 'orange'], ['cs', 'C#', 'orange'],
  ['xml', '<>', 'green'], ['dbc', 'DB', 'green'], ['a2l', 'A2', 'green'],
  ['json', '{}', 'yellow'], ['yaml yml', 'Y', 'yellow'], ['cfg ini', '=', 'yellow'],
  ['cmake mk', 'MK', 'red'], ['ld', 'LD', 'red'],
  ['md rst txt', 'T', 'grey'],
]
const BY_TYPE = new Map(KINDS.flatMap(([names, mark, color]) => names.split(' ').map((x): [string, Kind] => [x, { mark, color }])))

/** What a file is, by its name. The names of the build tools say more than their endings. */
export const kindOf = (name: string): Kind => BY_TYPE.get(/^(cmakelists\.txt|makefile)$/i.test(name) ? 'mk' : /\.([^.]+)$/.exec(name)?.[1]?.toLowerCase() ?? '') ?? { mark: '·', color: 'grey' }
