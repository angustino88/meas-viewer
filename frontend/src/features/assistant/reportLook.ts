import type { AnalysisStep, Cause } from '../../api/types'
import { type IconName, ICONS } from '../../shared/icons'
import { LEVELS, LIKELIHOOD } from './assistant'
import { escape as e } from './html'
import { counted, SOURCES, sourceOf } from './sources'

/** The look of the report: as the answer in Evidence.tsx, but as texts, because a saved file has no scripts and no styles of the tool. */

/** The names and the light colors of styles.css. colors.test.ts compares them. */
export const COLORS = {
  text: '#141b22', 'text-2': '#55616d', raised: '#e9edf0', chrome: '#f4f6f8', edge: '#84909b', grid: '#e6eaee', strong: '#1c2630',
  on: '#087c88', 'on-text': '#0b6e78', 'on-soft': '#cbe7ea', good: '#12703a', 'good-soft': '#e3f1e7', critical: '#b3261e', 'critical-soft': '#fbe3e1',
  'from-recording': '#0c7d87', 'from-recording-soft': '#e4f1f2', 'from-team': '#7444b4', 'from-team-soft': '#f0eaf7', 'from-others': '#9c1854', 'from-others-soft': '#f4e6ec', 'from-code': '#7e6f08', 'from-code-soft': '#f1efe4', 'from-person': '#55606b', 'from-person-soft': '#e9ecef',
}

export const STYLE = `:root{color-scheme:light;${Object.entries(COLORS).map(([name, color]) => `--${name}:${color}`).join(';')}}*{box-sizing:border-box}
body{max-width:900px;margin:0 auto;padding:32px 28px 48px;background:#fff;font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--text);overflow-wrap:anywhere}
h1{margin:2px 0 14px;font-size:26px;line-height:1.25}h2{margin:30px 0 6px;color:var(--on-text);font-size:18px;line-height:1.35}h3{margin:0;font-size:16px;line-height:1.5}p{margin:4px 0}a{color:var(--on-text)}
.muted,.kind,figcaption span,dt{color:var(--text-2)}.kind{margin:0;font-size:14px;font-weight:600}.lines,pre{white-space:pre-wrap}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px 22px;margin:0 0 16px}dt{font-size:13px}dd{margin:0}
.answer{margin:16px 0 0;padding:14px 18px;background:var(--on-soft);border-radius:8px;font-size:18px}
.list{margin:0;padding:0;list-style:none}.list>li{padding:11px 0;border-top:1px solid var(--grid)}.list>li:first-child{padding-top:4px;border-top:0}.list>li:last-child{padding-bottom:0}.title h3{display:inline}.out h3{color:var(--text-2);text-decoration:line-through}
.icon{flex:none;display:block;width:1em;height:1em;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.tag{display:inline-flex;align-items:center;gap:4px;padding:0 7px;background:var(--raised);border:1px solid transparent;border-radius:4px;font-size:13px;line-height:20px;white-space:nowrap}
.outcome .tag{margin-right:5px;font-weight:600}.unproved{color:var(--critical)}.tag:is(.confirmed,.met){background:var(--good-soft);color:var(--good)}.tag:is(.not_met,.more){background:var(--critical-soft);color:var(--critical)}.tag:is(.true,.can){background:var(--strong);color:#fff}.tag:is(.unknown,.unclear,.untested,.unchecked){background:none;border:1px dashed var(--edge);color:var(--text-2)}
.likelihood{display:inline-flex;align-items:center;gap:7px;min-width:112px;height:26px;margin-right:6px;padding:0 9px 0 8px;border:1px solid transparent;border-radius:4px;font-size:14px;font-weight:600;vertical-align:middle;white-space:nowrap}.likelihood .icon{width:16px;height:16px}
.bars{display:inline-flex;align-items:flex-end;justify-content:space-between;width:16px;height:14px}.bars i{width:4px;height:5px;background:currentColor;border-radius:1px;opacity:.3}.bars i:nth-child(2){height:9px}.bars i:nth-child(3){height:14px}.bars i.on{opacity:1}
.high{background:var(--on);color:#fff}.medium{background:var(--on-soft);color:var(--on-text)}.low{background:var(--raised);color:var(--text-2)}.was{background:var(--good);color:#fff}.likelihood.no{border:1px dashed var(--edge);color:var(--text-2)}
${Object.keys(SOURCES).map((s) => `.from-${s}{--from:var(--from-${s});--soft:var(--from-${s}-soft)}`).join('')}
.chip{display:inline-flex;align-items:center;gap:4px;height:22px;margin-left:3px;padding:0 7px 0 5px;background:var(--soft);border:1px solid transparent;border-radius:4px;color:var(--text);font-size:13px;font-weight:400;text-decoration:none;vertical-align:middle;white-space:nowrap}a.chip:hover{border-color:var(--from)}.chip .icon,.sources .icon{color:var(--from)}
figure{margin:0 0 26px}figcaption{margin-bottom:4px}figcaption span{display:block;font-size:14px}figure>svg{display:block;width:100%;height:auto}figure :is(th,td):nth-child(n+3){white-space:nowrap}
table{width:100%;margin:6px 0;border-collapse:collapse;font-size:13.5px;line-height:1.45}th,td{padding:5px 12px 5px 0;border-bottom:1px solid var(--grid);text-align:left;vertical-align:top}th{color:var(--text-2);font-weight:600}.place{min-width:150px}.results{overflow-wrap:normal}.results th{white-space:nowrap}.results .long{overflow-wrap:anywhere}td>i{display:inline-block;width:14px;height:3px;margin-right:7px;vertical-align:middle}
.sources{display:flex;flex-wrap:wrap;gap:2px 18px;margin:0 0 8px;padding:0;color:var(--text-2);font-size:14px;list-style:none}.sources li{display:inline-flex;align-items:center;gap:6px}.sources b{color:var(--text)}
.step{padding:12px 0;border-top:1px solid var(--grid)}.step h3 span{font-weight:400}.step .chip{min-width:46px;margin:0 5px 0 0}.step .unused{padding-left:0;background:none;color:var(--text-2)}.step>ul{margin:4px 0;padding-left:20px;font-size:14px}.small{font-size:14px}pre{margin:6px 0;padding:9px 12px;background:var(--chrome);border-radius:4px;font:13px/1.5 ui-monospace,Consolas,monospace}:target{background:var(--on-soft)}
@media screen and (max-width:700px){.results{display:block;overflow-x:auto}}
@page{margin:15mm}@media print{body{max-width:none;padding:0;font-size:11pt}h2,h3,figcaption,.sources{break-after:avoid}figure,.answer,.list>li,tr{break-inside:avoid}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}.screen{display:none}}`

export const icon = (name: IconName) => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name]}"/></svg>`

/** A state, always with its word */
export const tag = (state: string, word: string, sign?: IconName) => `<span class="tag ${state}">${sign ? icon(sign) : ''}${e(word)}</span>`

/** The number of a step in the color of its source. It leads to the step. */
export function chip(id: string, step?: AnalysisStep): string {
  const source = step ? sourceOf(step) : 'recording'
  return `<a class="chip from-${source}" href="#${e(id)}" title="${e(`${SOURCES[source].label} · ${step?.title ?? 'Step'}`)}">${icon(SOURCES[source].icon)}${e(id)}</a>`
}

/** The same before the text of the step itself. `used`: the answer relies on it. */
export const stepChip = (s: AnalysisStep, used: boolean) => `<span class="chip from-${sourceOf(s)}${used ? '' : ' unused'}">${icon(SOURCES[sourceOf(s)].icon)}${e(s.id)}</span>`

export function likelihood(of: Cause['likelihood'], was: boolean, out: boolean): string {
  if (was) return `<span class="likelihood was">${icon('check')}This was it</span>`
  if (out) return `<span class="likelihood no">${icon('close')}Ruled out</span>`
  return `<span class="likelihood ${of}"><span class="bars" aria-hidden="true">${[1, 2, 3].map((n) => `<i${n <= LEVELS[of] ? ' class="on"' : ''}></i>`).join('')}</span>${LIKELIHOOD[of]}</span>`
}

/** The legend of the colors: what the steps have looked into */
export const sourceCounts = (steps: AnalysisStep[]) => `<ul class="sources">${counted(steps).map(({ source, count }) => `<li class="from-${source}">${icon(SOURCES[source].icon)}${SOURCES[source].label} <b>${count}</b></li>`).join('')}</ul>`
