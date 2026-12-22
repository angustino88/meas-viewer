import type { Group, SignalInfo } from '../../api/types'

/** The functions of backend/app/processing/formula.py, with what the user has to know. */
export const FUNCTIONS: [name: string, example: string, meaning: string][] = [
  ['derivative', 'derivative(x)', 'Change per second'],
  ['integral', 'integral(x)', 'Area under the curve, in seconds'],
  ['mean', 'mean(x, 0.5)', 'Moving mean over 0.5 s, without delay'],
  ['delta', 'delta(x)', 'Difference to the previous sample'],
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

/**
 * The signals of all names in the formula. Typed names are looked up in the recording, as
 * long as only one signal has this name.
 */
export function resolveInputs(formula: string, inputs: Record<string, string>, groups: Group[], self?: string): { inputs: Record<string, string>; problem: string | null } {
  const result: Record<string, string> = {}
  const usable = groups.flatMap((g) => (g.sample_count ? g.signals.filter((s) => s.kind === 'numeric' && s.id !== self) : []))
  let problem: string | null = null
  for (const name of namesIn(formula)) {
    const chosen = inputs[name] && usable.some((s) => s.id === inputs[name]) ? inputs[name] : null
    const same = chosen ? [] : usable.filter((s) => aliasOf(s.name) === name)
    if (chosen) result[name] = chosen
    else if (same.length === 1) result[name] = same[0]!.id
    else problem ??= same.length ? `There are ${same.length} signals ${name}. Insert the right one from the list.` : `There is no signal ${name}.`
  }
  return { inputs: result, problem }
}
