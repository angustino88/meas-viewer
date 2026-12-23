import type { Group, SignalInfo } from '../../api/types'
import { type Found, signalsOf, usable } from '../workspace/compare'

/** The functions of backend/app/processing/formula.py, with what the user has to know. */
export const FUNCTIONS: [name: string, example: string, meaning: string][] = [
  ['derivative', 'derivative(x)', 'Change per second'],
  ['integral', 'integral(x)', 'Area under the curve, in seconds'],
  ['mean', 'mean(x, 0.5)', 'Moving mean over 0.5 s, without delay'],
  ['delta', 'delta(x)', 'Difference to the previous sample'],
  ['cycle_time', 'cycle_time(x)', 'Time since the previous sample, in seconds'],
  ['true_for', 'true_for(x > 5)', 'How long the condition has been true, in seconds'],
  ['count_true', 'count_true(x > 5)', 'How many times the condition has become true'],
  ['where', 'where(x > 5, a, b)', 'a if the condition is true, otherwise b'],
  ['min', 'min(a, b)', 'The smaller value'],
  ['max', 'max(a, b)', 'The larger value'],
  ['abs', 'abs(x)', 'Without the sign'],
  ['sqrt', 'sqrt(x)', 'Square root'],
]
const OTHERS = ['exp', 'log', 'log10', 'sin', 'cos', 'tan', 'asin', 'acos', 'atan', 'atan2', 'floor', 'ceil', 'round', 'sign', 'pi', 'e']
const KEYWORDS = ['and', 'as', 'assert', 'async', 'await', 'break', 'class', 'continue', 'def', 'del', 'elif', 'else', 'except', 'finally', 'for', 'from', 'global', 'if', 'import', 'in', 'is', 'lambda', 'nonlocal', 'not', 'or', 'pass', 'raise', 'return', 'try', 'while', 'with', 'yield', 'None', 'True', 'False']
const TAKEN = new Set([...FUNCTIONS.map(([name]) => name), ...OTHERS, ...KEYWORDS])

/** A signal name as it can stand in a formula: "XCP: n[rpm]" becomes "XCP_n_rpm". */
export function aliasOf(name: string): string {
  let alias = name.replace(/[^A-Za-z0-9_]+/g, '_').replace(/^_+|_+$/g, '') || 'signal'
  if (/^\d/.test(alias)) alias = `_${alias}`
  return TAKEN.has(alias) ? `${alias}_` : alias
}

/** The name for a signal in this formula: the one it already has, or a free one. */
export function nameFor(signal: SignalInfo, inputs: Record<string, string>): string {
  const known = Object.entries(inputs).find(([, id]) => id === signal.id)
  if (known) return known[0]
  const alias = aliasOf(signal.name)
  let name = alias
  for (let n = 2; inputs[name]; n++) name = `${alias}_${n}`
  return name
}

/** The names of signals in a formula. */
export const namesIn = (formula: string): string[] =>
  [...new Set((formula.match(/(?<![\w.])[A-Za-z_]\w*/g) ?? []).filter((name) => !TAKEN.has(name)))]

const isUsable = (found?: Found) => !!found && usable(found.signal, found.group)
const aliases = new WeakMap<Group[], Map<string, SignalInfo[]>>()

/** The usable signals by their names in formulas. Only made once, because a recording can have 500,000 signals. */
function aliasesOf(groups: Group[]): Map<string, SignalInfo[]> {
  let index = aliases.get(groups)
  if (!index) {
    index = new Map()
    for (const group of groups) for (const signal of group.signals) {
      if (!usable(signal, group)) continue
      const alias = aliasOf(signal.name)
      const same = index.get(alias)
      if (same) same.push(signal)
      else index.set(alias, [signal])
    }
    aliases.set(groups, index)
  }
  return index
}

/**
 * The signals of all names in the formula. Typed names are looked up in the recording, as
 * long as only one signal has this name.
 */
export function resolveInputs(formula: string, inputs: Record<string, string>, groups: Group[], self?: string): { inputs: Record<string, string>; problem: string | null } {
  const result: Record<string, string> = {}
  let problem: string | null = null
  for (const name of namesIn(formula)) {
    const chosen = inputs[name] && inputs[name] !== self && isUsable(signalsOf(groups).get(inputs[name])) ? inputs[name] : null
    const same = chosen ? [] : (aliasesOf(groups).get(name) ?? []).filter((s) => s.id !== self)
    if (chosen) result[name] = chosen
    else if (same.length === 1) result[name] = same[0]!.id
    else problem ??= same.length ? `There are ${same.length} signals ${name}. Insert the right one from the list.` : `There is no signal ${name}.`
  }
  return { inputs: result, problem }
}
