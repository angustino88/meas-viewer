import type { Analysis, AnalysisStep, Cause, Group, KeptAnalysis, LogicCheck, RequirementCheck, Rule, Setters } from '../../api/types'
import { formatSeconds, formatStart } from '../../shared/format'
import { AREAS, KINDS, left, LOGIC, LOGIC_ICONS, namesOf, ORIGINS, ruleSays, setName, SETTERS, whyUnknown } from '../code/code'
import { unprovedText, verdict } from './causes'
import { OFFERS, offerText, OUTCOMES, ruledOut, timeOf } from './assistant'
import { escape as e } from './html'
import { chip, likelihood, sourceCounts, stepChip, STYLE, tag } from './reportLook'
import { allowed, inOrder, requirementSays, STATE_ICONS, STATES } from './requirements'
import { partsOf } from './results'
import { GIVEN, reliedOn, sourceTitle } from './sources'

/** The recording, for the head of the report. An archived answer still knows this much of it. */
export interface About { id: string; filename: string; format: string; start_time_ns: string | null; duration_ns: number | null }

const day = (iso: string) => new Date(iso).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })
const lines = (text: string) => (text ? `<p class="lines">${e(text)}</p>` : '')
const part = (title: string, items: string[]) => (items.join('') ? `<h2>${title}</h2>${items.join('')}` : '')
const list = (title: string, items: string[]) => part(title, items.length ? [`<ul class="list">${items.join('')}</ul>`] : [])

/** What people say about the answer. This is the first thing that a reader has to know. */
function outcomeOf({ outcome, result, cause, case: known }: Analysis): string {
  if (!outcome || !result?.causes.length) return ''
  const it = cause === null ? null : result.causes[cause]
  const told = {
    confirmed: `${it ? `The cause was: ${e(it.title)}.` : 'It was something else than the causes below.'}${known ? ` See the case “${e(known.title)}” in the knowledge.` : ''}`,
    open: 'Nobody has said yet which of the causes below it was.',
    wrong: 'People have checked the causes below, and none of them was it.',
    settled: 'Somebody has said that this answer does not need one. No cause was confirmed.',
  }[outcome]
  return `<p class="outcome">${tag(outcome, OUTCOMES[outcome], outcome === 'confirmed' ? 'check' : undefined)} ${told}</p>`
}

/** Only such a word may break, else the table would be wider than the page */
const LONG = /\S{30}/
/** The result of a step. Other recordings get the names of their files, which the AI does not know. */
function resultOf(text: string, recordings: { name: string; filename: string }[]): string {
  const files = new Map(recordings.map((r) => [r.name, r.filename]))
  const told = new Set<string>()
  const named = text.replace(/^R\d+(?= )/gm, (name) => { const file = files.get(name); if (!file) return name; told.add(name); return `${name} ${file}` })
  const left = recordings.filter((r) => !told.has(r.name))
  return partsOf(named).map((p) => (p.kind === 'text' ? `<pre>${e(p.text)}</pre>`
    : `<table class="results"><thead><tr>${p.head.map((h) => `<th>${e(h)}</th>`).join('')}</tr></thead><tbody>${p.rows.map((r) => `<tr>${r.map((c) => `<td${LONG.test(c) ? ' class="long"' : ''}>${e(c)}</td>`).join('')}</tr>`).join('')}</tbody></table>`)).join('')
    + (left.length ? `<ul>${left.map((r) => `<li>${e(r.name)}: ${e(r.filename)}</li>`).join('')}</ul>` : '')
}

/** What the test of a cause says, with the colors of the requirements */
const tested = ({ tested: of, order }: Pick<Cause, 'tested' | 'order'>) => {
  if (!of) return ''
  const { label, icon, tone } = verdict(of, order)
  return ` ${tag({ good: 'met', some: 'some', bad: 'not_met' }[tone], `Tested: ${label}`, icon)}`
}
/** The conditions of the source code without the code, because a report can go to anybody. */
const logicOf = (checks: LogicCheck[]) => `<table><thead><tr><th>At ${e(formatSeconds(checks[0]!.at_ns, 3))} s</th><th>Condition</th><th>Values</th><th class="place">Place in the code</th></tr></thead><tbody>${checks.map((c) =>
  `<tr><td>${tag(c.state, LOGIC[c.state], LOGIC_ICONS[c.state])}</td><td>${e([c.formula, whyUnknown(c)].filter(Boolean).join('. '))}</td><td>${c.values.map((v) => e(`${v.name}: ${v.value}`)).join('<br>')}</td><td>${e(`${c.path}:${c.line}`)}</td></tr>`).join('')}</tbody></table>`
const settersOf = (x: Setters) => `<p><b>${e(setName(x))}</b> at ${e(formatSeconds(x.at_ns, 3))} s. ${e(left(x))}</p><table><thead><tr><th class="place">Place in the code</th><th>Result</th><th>Conditions</th></tr></thead><tbody>${x.places.map((p) =>
  `<tr><td>${e(`${p.path}:${p.line}`)}${p.function && `<br><span class="muted">${e(p.function)}</span>`}</td><td>${tag(p.state, SETTERS[p.state])}</td><td>${[e(p.why), ...p.checks.map((c) => e(`${LOGIC[c.state]}: ${[c.formula, whyUnknown(c), c.values.map((v) => `${v.name}: ${v.value}`).join(', ')].filter(Boolean).join('. ')}`))].filter(Boolean).join('<br>')}</td></tr>`).join('')}</tbody></table>`
const ruleOf = (x: Rule) => `<p><b>${e(ruleSays(x))}</b></p><table><tbody><tr><th>${ORIGINS[x.origin]}</th><td>${x.checks.map((c, i) => `${i ? (x.match === 'all' ? 'and ' : 'or ') : ''}${e(c.formula || `${c.why || 'A condition'}, not recorded`)} <span class="muted">${e(`${c.path}:${c.line}`)}</span>`).join('<br>')}</td></tr><tr><th>The recording</th><td>${e(x.seen)}</td></tr></tbody></table>`
  + (x.differences.length ? `<table><thead><tr><th>Time</th><th>Difference</th><th>Values</th></tr></thead><tbody>${x.differences.map((d) => `<tr><td>${e(timeOf({ start: d.start_ns, end: d.end_ns }))}</td><td>${tag(d.kind, KINDS[d.kind])}</td><td>${d.values.map((v) => e(`${v.name}: ${v.value}`)).join('<br>')}</td></tr>`).join('')}</tbody></table>` : '')
const requirementsOf = (checks: RequirementCheck[]) => `<table><thead><tr><th>Requirement</th><th>Result</th><th>What was checked</th></tr></thead><tbody>${inOrder(checks).map((x) =>
  `<tr><td><b>${e(x.id)}</b><div class="lines">${e(x.text)}</div></td><td>${tag(x.state, STATES[x.state], STATE_ICONS[x.state])}<br>${e(requirementSays(x))}${x.times.map((t) => `<br>${e(timeOf({ start: t.start_ns, end: t.end_ns }))}: <span class="muted">${e(t.values.map((v) => `${v.name}: ${v.value}`).join(', '))}</span>`).join('')}</td><td>${x.must ? `When: ${e(x.when || 'always')}<br>Must be true: ${e(x.must + allowed(x))}` : ''}</td></tr>`).join('')}</tbody></table>`
const stepResult = (s: AnalysisStep) => (s.requirement ? requirementsOf([s.requirement]) : s.logic?.length ? logicOf(s.logic) : s.setters ? settersOf(s.setters) : s.rule ? ruleOf(s.rule)
  : s.places?.length ? `<p class="muted">The code is not in this report. Places: ${s.places.map((p) => e(`${p.path}:${p.line}`)).join(', ')}</p>`
    : resultOf(s.text, s.recordings))

/** The report of the assistant as one page that everybody can open, print or attach to a ticket. `curves` are finished figures, see curves.ts. `link`: where the recording can be opened. */
export function reportPage(x: Analysis, about: About, groups: Group[], curves: string[] = [], link = ''): string {
  const { result, steps } = x
  const kept = 'kept_at' in x ? (x as KeptAnalysis) : null
  const known = new Map(steps.map((s) => [s.id, s]))
  const evidence = (ids: string[]) => ids.map((id) => ` ${chip(id, known.get(id))}`).join('')
  const used = reliedOn(result?.causes ?? [], result?.advice)
  const confirmed = x.outcome === 'confirmed' ? x.cause : null
  const facts: [string, string | false | null][] = [
    ['Recording', about.filename],
    ['Measured', about.start_time_ns && formatStart(about.start_time_ns, about.format !== 'blf' && about.format !== 'asc')],
    ['Length', about.duration_ns !== null && `${formatSeconds(about.duration_ns, 1)} s`],
    [`Ticket${x.tickets && x.tickets.length > 1 ? 's' : ''}`, (x.tickets ?? []).map((t) => `${t.key}: ${t.title}`).join('; ')],
    ['Goes on with', x.begins],
    ['Asked by', x.by],
    ['Asked on', day(x.created_at)],
    ['About', kept && kept.start_ns !== null && kept.end_ns !== null && timeOf({ start: kept.start_ns, end: kept.end_ns })],
    ['Knowledge for', x.tags.join(', ')],
    ['Look only in', x.where],
    ['Source code', x.code && namesOf(x.code)],
  ]
  const rank = (i: number) => (i === confirmed ? 0 : x.ruled_out[i] ? 2 : 1)
  const cause = ([c, i]: [Cause, number]) => {
    const was = i === confirmed, out = !was && x.ruled_out[i]
    return `<li${out ? ' class="out"' : ''}><div class="title">${likelihood(c.likelihood, was, !!out)} <h3>${e(c.title)}</h3>${evidence(c.evidence)}${tested(c)}</div>${out ? lines(ruledOut(out)) : ''}${c.area ? `<p>${tag('', AREAS[c.area])}${c.places?.length ? ` ${c.places.map((p) => e(`${p.path}:${p.line}`)).join(', ')}` : ''}</p>` : ''}${lines(c.why)}${c.evidence.length ? '' : '<p class="muted small">Nothing in this recording shows it.</p>'}</li>`
  }
  const advice = (kind: 'fix' | 'test') => result!.advice.filter((a) => a.kind === kind).map((a) => `<li><div class="title"><h3>${e(a.text)}</h3>${evidence(a.evidence)}</div>${lines(a.why)}</li>`)
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${e(x.question.slice(0, 80))}</title><style>${STYLE}</style></head><body>
<p class="kind">Meadas, report of the assistant</p>
<h1>${e(x.question)}</h1>
<dl>${facts.map(([name, value]) => (value ? `<div><dt>${name}</dt><dd>${e(value)}</dd></div>` : '')).join('')}</dl>
${outcomeOf(x)}
<p class="muted">An AI has written this from the results below. It can be wrong, so please check it.${link && ` <a class="screen" href="${e(link)}" target="_blank" rel="noopener">Open the recording in Meadas</a>`}</p>
${kept ? `<p class="muted">The recording was deleted on ${e(day(kept.kept_at))}, so there are no curves.${kept.outdated ? ' Somebody has marked this answer as outdated.' : ''}</p>` : ''}
${result ? `<p class="answer lines">${e(result.summary)}</p>${unprovedText(result) && `
<p class="unproved">${e(unprovedText(result))}</p>`}
${list('Possible causes', result.causes.map((c, i): [Cause, number] => [c, i]).sort((a, b) => rank(a[1]) - rank(b[1])).map(cause))}
${part('Requirements', result.requirements?.length ? [requirementsOf(result.requirements)] : [])}
${part('Rule and recording', result.rule ? [ruleOf(result.rule)] : [])}
${part('Who has set it', result.setters ? [settersOf(result.setters)] : [])}
${part('Logic in the code', result.logic?.length ? [logicOf(result.logic)] : [])}
${part('Curves', curves)}
${list('Fixes', advice('fix'))}
${list('Further tests', advice('test'))}
${list('What it has assumed', (result.assumed ?? []).map((o) => `<li>${e(o)}</li>`))}
${list('What is still open', result.open.map((o) => `<li>${e(o)}</li>`))}
${list('To look at in Meadas', result.offers.map((o) => `<li><h3>${e(o.title)}</h3><p class="muted">${OFFERS[o.kind]}: ${e(offerText(o, groups))}</p></li>`))}` : ''}
${part('What the assistant did', steps.length ? [sourceCounts(steps), ...steps.map((s) => `<section class="step" id="${e(s.id)}"><h3>${stepChip(s, used.has(s.id))} ${e(s.title)}${s.detail && ` <span>${e(s.detail)}</span>`}</h3>${s.given || s.why ? `<p class="muted small lines">${s.given ? GIVEN : e(s.why)}</p>` : ''}${s.cause ? `<p>${tested({ tested: s.cause.state, order: s.cause.order })}</p>` : ''}${stepResult(s)}${s.sources.length ? `<p class="muted small">Sources: ${s.sources.map((k) => `${e(k.name)} ${e(sourceTitle(k))}${k.page ? `, page ${k.page}` : ''}`).join('; ')}</p>` : ''}</section>`)] : [])}
</body></html>`
}

/** drive.blf and "Why does it stall?" as drive_why_does_it_stall.html */
export const reportName = (filename: string, question: string) =>
  `${filename.replace(/\.[^.]+$/, '')}_${question.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '_').replace(/^_+|_+$/g, '').slice(0, 50) || 'report'}.html`
