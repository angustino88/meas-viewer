import type { Analysis, Group } from '../../api/types'
import { LIKELIHOOD, OFFERS, offerText, ruledOut } from './assistant'

const SIGNS: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
/** Texts come from files, people and the AI, so nothing in them can be a part of the page. */
export const escape = (text: string) => text.replace(/[&<>"']/g, (x) => SIGNS[x]!)

const STYLE = `body{max-width:860px;margin:32px auto;padding:0 20px;font:16px/1.5 system-ui,sans-serif;color:#141b22}
h1{font-size:24px;margin-bottom:4px}h2{font-size:19px;margin-top:28px}h3{font-size:16px;margin:16px 0 2px}p{margin:4px 0}
.muted{color:#56626d}.lines,pre{white-space:pre-wrap;overflow-wrap:anywhere}pre{padding:8px 10px;background:#f4f6f8;border:1px solid #ccd3da;font:13px/1.45 ui-monospace,Consolas,monospace}
a{color:inherit}@media print{body{margin:0}h3{break-after:avoid}}`

/** The report of the assistant as one page that everybody can open, print or attach to a ticket. */
export function reportPage(x: Analysis, filename: string, groups: Group[]): string {
  const e = escape
  const { result, steps } = x
  const evidence = (ids: string[]) => (ids.length ? `<p class="muted">Evidence: ${ids.map((id) => `<a href="#${e(id)}">${e(id)}</a>`).join(', ')}</p>` : '<p class="muted">No evidence in this recording.</p>')
  const lines = (text: string) => (text ? `<p class="lines">${e(text)}</p>` : '')
  const part = (title: string, items: string[]) => (items.length ? `<h2>${title}</h2>${items.join('')}` : '')
  const advice = (kind: 'fix' | 'test') => result!.advice.filter((a) => a.kind === kind).map((a) => `<h3>${e(a.text)}</h3>${lines(a.why)}${a.evidence.length ? evidence(a.evidence) : ''}`)
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${e(x.question.slice(0, 80))}</title><style>${STYLE}</style></head><body>
<h1>${e(x.question)}</h1>
<p class="muted">Recording ${e(filename)} · asked by ${e(x.by)} · ${e(new Date(x.created_at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' }))}</p>
${x.tags.length ? `<p class="muted">Knowledge for ${e(x.tags.join(', '))}</p>
` : ''}${x.where ? `<p class="muted">Look only in ${e(x.where)}</p>
` : ''}<p class="muted">Written by an AI from the results below. It can be wrong, so please check it.</p>
${result ? `${lines(result.summary)}
${part('Possible causes', result.causes.map((c, i) => `<h3>${e(c.title)} <span class="muted">(${x.ruled_out[i] ? 'ruled out' : LIKELIHOOD[c.likelihood].toLowerCase()})</span></h3>${x.ruled_out[i] ? `<p class="lines">${e(ruledOut(x.ruled_out[i]))}</p>` : ''}${lines(c.why)}${evidence(c.evidence)}`))}
${part('Fixes', advice('fix'))}
${part('Further tests', advice('test'))}
${part('To look at in Meadas', result.offers.map((o) => `<h3>${e(o.title)}</h3><p class="muted">${OFFERS[o.kind]}: ${e(offerText(o, groups))}</p>`))}
${part('What is still open', result.open.map((o) => lines(o)))}` : ''}
${part('What the assistant has done', steps.map((s) => `<h3 id="${e(s.id)}">${e(s.id)} ${e(s.title)}${s.detail && `: ${e(s.detail)}`}</h3>${lines(s.why)}<pre>${e(s.text)}</pre>${s.recordings.length ? `<p class="muted">${s.recordings.map((r) => `${e(r.name)}: ${e(r.filename)}`).join('<br>')}</p>` : ''}`))}
</body></html>`
}

/** drive.blf and "Why does it stall?" as drive_why_does_it_stall.html */
export const reportName = (filename: string, question: string) =>
  `${filename.replace(/\.[^.]+$/, '')}_${question.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '_').replace(/^_+|_+$/g, '').slice(0, 50) || 'report'}.html`
