import type { Analysis, AnalysisStep, Cause, Group, KeptAnalysis, LogicCheck, RequirementCheck, Rule, Setters } from '../../api/types'
import { formatSeconds, formatStart } from '../../shared/format'
import { AREAS, KINDS, left, LOGIC, namesOf, ORIGINS, ruleSays, setName, SETTERS, whyUnknown } from '../code/code'
import { LIKELIHOOD, OFFERS, offerText, OUTCOMES, ruledOut, timeOf } from './assistant'
import { escape as e } from './html'
import { allowed, inOrder, requirementSays, STATES } from './requirements'
import { partsOf } from './results'

/** The recording, for the head of the report. An archived answer still knows this much of it. */
export interface About { id: string; filename: string; format: string; start_time_ns: string | null; duration_ns: number | null }

const STYLE = `:root{color-scheme:light}*{box-sizing:border-box}
body{max-width:900px;margin:0 auto;padding:32px 28px 48px;background:#fff;font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:#141b22;overflow-wrap:anywhere}
h1{margin:2px 0 14px;font-size:26px;line-height:1.25}h2{margin:34px 0 10px;padding-bottom:5px;border-bottom:2px solid #141b22;font-size:19px}h3{margin:0;font-size:16px;line-height:1.4}p{margin:4px 0}a{color:#0b6e78}
.kind,.muted,figcaption span,dt{color:#55616d}.kind{margin:0;font-size:14px;font-weight:600}.lines,pre{white-space:pre-wrap}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px 22px;margin:0 0 18px}dt{font-size:13px}dd{margin:0}
.outcome{margin:0 0 6px;padding:10px 14px;background:#f1f4f6;border:1px solid #ccd3da;border-radius:6px}.outcome.confirmed{background:#e3f1e7;border-color:#12703a}
.answer{font-size:18px}.causes,.advice{margin:0;padding:0;list-style:none}
.causes li{display:grid;grid-template-columns:104px 1fr;gap:14px;padding:12px 0;border-top:1px solid #dfe4e8}.advice li{padding:9px 0;border-top:1px solid #dfe4e8}:is(.causes,.advice) li:first-child{border-top:0}
.badge{justify-self:start;align-self:start;padding:1px 8px;border:1px solid #7d8994;border-radius:4px;font-size:13px;white-space:nowrap}.badge.high{background:#141b22;border-color:#141b22;color:#fff}.badge.was{background:#12703a;border-color:#12703a;color:#fff}.badge.low{border-style:dashed;color:#55616d}
.out h3{color:#55616d;text-decoration:line-through}.evidence{font-size:14px}
figure{margin:0 0 26px}figcaption{margin-bottom:4px}figcaption span{display:block;font-size:14px}svg{display:block;width:100%;height:auto}figure :is(th,td):nth-child(n+3){white-space:nowrap}
table{width:100%;margin:6px 0;border-collapse:collapse;font-size:13.5px;line-height:1.4}th,td{padding:4px 12px 4px 0;border-bottom:1px solid #dfe4e8;text-align:left;vertical-align:top}th{color:#55616d;font-weight:600}td i{display:inline-block;width:14px;height:3px;margin-right:7px;vertical-align:middle}
.step{margin-bottom:22px}.step h3 span{font-weight:400}.step>ul{margin:4px 0;padding-left:20px;font-size:14px}pre{margin:6px 0;padding:9px 12px;background:#f4f6f8;border:1px solid #dfe4e8;border-radius:4px;font:13px/1.5 ui-monospace,Consolas,monospace}:target{background:#fbeecb}
@media(max-width:560px){.causes li{grid-template-columns:1fr;gap:4px}}
@page{margin:15mm}@media print{body{max-width:none;padding:0;font-size:11pt}h2,h3,figcaption{break-after:avoid}figure,.causes li,.advice li,tr{break-inside:avoid}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}.screen{display:none}}`

const day = (iso: string) => new Date(iso).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })
const lines = (text: string) => (text ? `<p class="lines">${e(text)}</p>` : '')
const part = (title: string, items: string[], list = '') => (items.length ? `<h2>${title}</h2>${list ? `<ul class="${list}">${items.join('')}</ul>` : items.join('')}` : '')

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
  return `<p class="outcome ${outcome}"><b>${OUTCOMES[outcome]}.</b> ${told}</p>`
}

/** The result of a step. Other recordings get the names of their files, which the AI does not know. */
function resultOf(text: string, recordings: { name: string; filename: string }[]): string {
  const files = new Map(recordings.map((r) => [r.name, r.filename]))
  const told = new Set<string>()
  const named = text.replace(/^R\d+(?= )/gm, (name) => { const file = files.get(name); if (!file) return name; told.add(name); return `${name} ${file}` })
  const left = recordings.filter((r) => !told.has(r.name))
  return partsOf(named).map((p) => (p.kind === 'text' ? `<pre>${e(p.text)}</pre>`
    : `<table><thead><tr>${p.head.map((h) => `<th>${e(h)}</th>`).join('')}</tr></thead><tbody>${p.rows.map((r) => `<tr>${r.map((c) => `<td>${e(c)}</td>`).join('')}</tr>`).join('')}</tbody></table>`)).join('')
    + (left.length ? `<ul>${left.map((r) => `<li>${e(r.name)}: ${e(r.filename)}</li>`).join('')}</ul>` : '')
}

/** The conditions of the source code without the code, because a report can go to anybody. */
const logicOf = (checks: LogicCheck[]) => `<table><thead><tr><th>At ${e(formatSeconds(checks[0]!.at_ns, 3))} s</th><th>Condition</th><th>Values</th><th>Place in the code</th></tr></thead><tbody>${checks.map((c) =>
  `<tr><td>${LOGIC[c.state]}</td><td>${e([c.formula, whyUnknown(c)].filter(Boolean).join('. '))}</td><td>${c.values.map((v) => e(`${v.name}: ${v.value}`)).join('<br>')}</td><td>${e(`${c.path}:${c.line}`)}</td></tr>`).join('')}</tbody></table>`
const settersOf = (x: Setters) => `<p><b>${e(setName(x))}</b> at ${e(formatSeconds(x.at_ns, 3))} s. ${e(left(x))}</p><table><thead><tr><th>Place in the code</th><th>Result</th><th>Conditions</th></tr></thead><tbody>${x.places.map((p) =>
  `<tr><td>${e(`${p.path}:${p.line}`)}${p.function && `<br><span class="muted">${e(p.function)}</span>`}</td><td>${SETTERS[p.state]}</td><td>${[e(p.why), ...p.checks.map((c) => e(`${LOGIC[c.state]}: ${[c.formula, whyUnknown(c), c.values.map((v) => `${v.name}: ${v.value}`).join(', ')].filter(Boolean).join('. ')}`))].filter(Boolean).join('<br>')}</td></tr>`).join('')}</tbody></table>`
const ruleOf = (x: Rule) => `<p><b>${e(ruleSays(x))}</b></p><table><tbody><tr><th>${ORIGINS[x.origin]}</th><td>${x.checks.map((c, i) => `${i ? (x.match === 'all' ? 'and ' : 'or ') : ''}${e(c.formula || `${c.why || 'A condition'}, not recorded`)} <span class="muted">${e(`${c.path}:${c.line}`)}</span>`).join('<br>')}</td></tr><tr><th>The recording</th><td>${e(x.seen)}</td></tr></tbody></table>`
  + (x.differences.length ? `<table><thead><tr><th>Time</th><th>Difference</th><th>Values</th></tr></thead><tbody>${x.differences.map((d) => `<tr><td>${e(timeOf({ start: d.start_ns, end: d.end_ns }))}</td><td>${KINDS[d.kind]}</td><td>${d.values.map((v) => e(`${v.name}: ${v.value}`)).join('<br>')}</td></tr>`).join('')}</tbody></table>` : '')
const requirementsOf = (checks: RequirementCheck[]) => `<table><thead><tr><th>Requirement</th><th>Result</th><th>What was checked</th></tr></thead><tbody>${inOrder(checks).map((x) =>
  `<tr><td><b>${e(x.id)}</b><div class="lines">${e(x.text)}</div></td><td><b>${STATES[x.state]}</b><br>${e(requirementSays(x))}${x.times.map((t) => `<br>${e(timeOf({ start: t.start_ns, end: t.end_ns }))}: <span class="muted">${e(t.values.map((v) => `${v.name}: ${v.value}`).join(', '))}</span>`).join('')}</td><td>${x.must ? `When: ${e(x.when || 'always')}<br>Must be true: ${e(x.must + allowed(x))}` : ''}</td></tr>`).join('')}</tbody></table>`
const stepResult = (s: AnalysisStep) => (s.requirement ? requirementsOf([s.requirement]) : s.logic?.length ? logicOf(s.logic) : s.setters ? settersOf(s.setters) : s.rule ? ruleOf(s.rule)
  : s.places?.length ? `<p class="muted">The code is not in this report. Places: ${s.places.map((p) => e(`${p.path}:${p.line}`)).join(', ')}</p>`
    : resultOf(s.text, s.recordings))

/** The report of the assistant as one page that everybody can open, print or attach to a ticket. `curves` are finished figures, see curves.ts. `link`: where the recording can be opened. */
export function reportPage(x: Analysis, about: About, groups: Group[], curves: string[] = [], link = ''): string {
  const { result, steps } = x
  const kept = 'kept_at' in x ? (x as KeptAnalysis) : null
  const titles = new Map(steps.map((s) => [s.id, s.title]))
  const evidence = (ids: string[], none = '') => (ids.length ? `<p class="evidence muted">Evidence: ${ids.map((id) => `<a href="#${e(id)}">${e(id)} ${e(titles.get(id) ?? '')}</a>`).join(', ')}</p>` : none)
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
    return `<li${out ? ' class="out"' : ''}><span class="badge ${was ? 'was' : out ? 'low' : c.likelihood}">${was ? 'This was it' : out ? 'Ruled out' : LIKELIHOOD[c.likelihood]}</span><div><h3>${e(c.title)}</h3>${out ? lines(ruledOut(out)) : ''}${c.area ? `<p class="muted">${AREAS[c.area]}${c.places?.length ? `: ${c.places.map((p) => e(`${p.path}:${p.line}`)).join(', ')}` : ''}</p>` : ''}${lines(c.why)}${evidence(c.evidence, '<p class="evidence muted">Nothing in this recording shows it.</p>')}</div></li>`
  }
  const advice = (kind: 'fix' | 'test') => result!.advice.filter((a) => a.kind === kind).map((a) => `<li><h3>${e(a.text)}</h3>${lines(a.why)}${evidence(a.evidence)}</li>`)
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${e(x.question.slice(0, 80))}</title><style>${STYLE}</style></head><body>
<p class="kind">Meadas, report of the assistant</p>
<h1>${e(x.question)}</h1>
<dl>${facts.map(([name, value]) => (value ? `<div><dt>${name}</dt><dd>${e(value)}</dd></div>` : '')).join('')}</dl>
${outcomeOf(x)}
<p class="muted">An AI has written this from the results below. It can be wrong, so please check it.${link && ` <a class="screen" href="${e(link)}" target="_blank" rel="noopener">Open the recording in Meadas</a>`}</p>
${kept ? `<p class="muted">The recording was deleted on ${e(day(kept.kept_at))}, so there are no curves.${kept.outdated ? ' Somebody has marked this answer as outdated.' : ''}</p>` : ''}
${result ? `<h2>Answer</h2><p class="answer lines">${e(result.summary)}</p>
${part('Possible causes', result.causes.map((c, i): [Cause, number] => [c, i]).sort((a, b) => rank(a[1]) - rank(b[1])).map(cause), 'causes')}
${part('Requirements', result.requirements?.length ? [requirementsOf(result.requirements)] : [])}
${part('Rule and recording', result.rule ? [ruleOf(result.rule)] : [])}
${part('Who has set it', result.setters ? [settersOf(result.setters)] : [])}
${part('Logic in the code', result.logic?.length ? [logicOf(result.logic)] : [])}
${part('Curves', curves)}
${part('Fixes', advice('fix'), 'advice')}
${part('Further tests', advice('test'), 'advice')}
${part('What is still open', result.open.map((o) => `<li>${e(o)}</li>`), 'advice')}
${part('To look at in Meadas', result.offers.map((o) => `<li><h3>${e(o.title)}</h3><p class="muted">${OFFERS[o.kind]}: ${e(offerText(o, groups))}</p></li>`), 'advice')}` : ''}
${part('What the assistant did', steps.map((s) => `<section class="step" id="${e(s.id)}"><h3>${e(s.id)} ${e(s.title)}${s.detail && `: <span>${e(s.detail)}</span>`}</h3>${s.why ? `<p class="muted lines">${e(s.why)}</p>` : ''}${stepResult(s)}${s.sources.length ? `<p class="muted evidence">Sources: ${s.sources.map((k) => `${e(k.name)} ${e(k.title)}${k.page ? `, page ${k.page}` : ''}`).join('; ')}</p>` : ''}</section>`))}
</body></html>`
}

/** drive.blf and "Why does it stall?" as drive_why_does_it_stall.html */
export const reportName = (filename: string, question: string) =>
  `${filename.replace(/\.[^.]+$/, '')}_${question.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '_').replace(/^_+|_+$/g, '').slice(0, 50) || 'report'}.html`
