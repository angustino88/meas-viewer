/**
 * Draws the pictures of docs/design/teams.md: screens that do not exist yet, with the styles, the fonts and the icons of the tool.
 * Everything in them is invented.
 *
 *   node teams.mjs            all pictures
 *   node teams.mjs join       only this one
 *
 * It uses Playwright of docs/manual, see the README there.
 */
import { readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { ICONS } from '../../../frontend/src/shared/icons.ts'

const HERE = import.meta.dirname
const FRONTEND = join(HERE, '..', '..', '..', 'frontend')
const { chromium } = createRequire(join(HERE, '..', '..', 'manual', 'package.json'))('playwright')

// ------------------------------------------------------------------ parts of the tool

const icon = (name, size = 16) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${ICONS[name]}"/></svg>`
const initials = (name) => name.split(' ').map((x) => x[0]).join('')
const avatar = (name) => `<span class="avatar">${initials(name)}</span>`
const euro = (x) => `€${x.toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
const meter = (part) => `<span class="meter ${part >= 1 ? 'critical' : part >= 0.8 ? 'warning' : ''}"><i style="width:${Math.min(part, 1) * 100}%"></i></span>`
const bar = (name) => `<header class="appbar"><a class="brand">${icon('wave', 20)}<h1>Meadas</h1></a><span class="spacer"></span><button>${icon('book')} Guide</button><button class="icon-button">${icon('moon')}</button><button class="icon-button">${icon('bell')}</button><button class="who">${avatar(name)} ${name} ${icon('down', 14)}</button></header>`
const page = (who, content) => `<div class="files admin">${bar(who)}<main>${content}</main></div>`
const tile = (label, value, part, about) => `<div class="card tile"><span>${label}</span><b>${value}</b>${part === null ? '' : meter(part)}<span class="muted small">${about}</span></div>`
const table = (head, rows) => `<table class="report-table"><thead><tr>${head.map((x) => (x.startsWith('>') ? `<th class="right">${x.slice(1)}</th>` : `<th>${x}</th>`)).join('')}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((x, i) => `<td${head[i].startsWith('>') ? ' class="right"' : ''}>${x}</td>`).join('')}</tr>`).join('')}</tbody></table>`
const select = (x) => `<select><option>${x}</option></select>`

/** Columns for the days of a month, as in the report of the tool */
function days(values, most, width = 560) {
  const [left, top, bottom, height] = [46, 22, 24, 190]
  const slot = (width - left - 14) / 31
  const y = (v) => top + (height - top - bottom) * (1 - v / most)
  const best = values.reduce((a, b) => (b[1] > a[1] ? b : a))
  return `<div class="day-chart"><svg width="${width}" height="${height}">
    ${[0, most / 2, most].map((v) => `<line class="grid" x1="${left}" x2="${width - 14}" y1="${y(v)}" y2="${y(v)}"/><text x="${left - 8}" y="${y(v) + 4}" text-anchor="end">€${v}</text>`).join('')}
    ${[4, 11, 18, 25].map((d) => `<text x="${left + (d - 0.5) * slot}" y="${height - 6}" text-anchor="middle">${d} Jan</text>`).join('')}
    ${values.map(([d, v]) => `<rect class="column" x="${left + (d - 1) * slot + 1}" y="${y(v)}" width="${slot - 2}" height="${y(0) - y(v)}" rx="2"/>`).join('')}
    <text class="value" x="${left + (best[0] - 0.5) * slot}" y="${y(best[1]) - 7}" text-anchor="middle">${euro(best[1])}</text></svg></div>`
}
const bars = (rows) => `<ul class="bars">${rows.map(([name, v]) => `<li><span><span>${name}</span><span class="track"><i class="size" style="width:${(v / rows[0][1]) * 100}%"></i></span><span class="end">${euro(v)}</span></span></li>`).join('')}</ul>`

// ------------------------------------------------------------------ what is in the pictures

const SPENT = [[4, 12.4], [5, 18.2], [6, 24.6], [7, 20.1], [8, 9.8], [11, 26.3], [12, 31.7], [13, 22.5], [14, 17.9], [15, 14.2], [18, 28.4], [19, 35.6], [20, 21.3], [21, 16.9], [22, 12.5]]
const PEOPLE = [['Ann Example', 'Manager', 98.2, '22 Jan 2027'], ['Bob Example', 'Member', 74.1, '22 Jan 2027'], ['Carla Example', 'Member', 58.4, '21 Jan 2027'], ['David Example', 'Manager', 46.3, '22 Jan 2027'], ['Emma Example', 'Member', 35.4, '19 Jan 2027'], ['Farid Example', 'Member', 0, '11 Jan 2027']]
const USES = [['AI Assistant', 281.1], ['Search in the signal list', 22.3], ['Signals of the vehicle view', 9]]
const TEAMS = [
  ['Brake systems', 'Cost center 4711', 'Ann Example, David Example', 6, 312.4, 500, 640, 1000],
  ['Driver assistance', 'Cost center 4720', 'Grace Example', 14, 861, 1000, 1700, 2000],
  ['Powertrain', 'Cost center 4802', 'Henry Example', 9, 148.2, 400, 420, 1000],
  ['Test bench', 'Cost center 4810', 'Ines Example', 4, 0, 0, 310, 500],
]
const sum = (list) => list.reduce((a, b) => a + b, 0)
const same = (a, b) => { if (Math.abs(a - b) > 0.001) throw new Error(`The numbers do not fit: ${a} and ${b}`) }
const SUM = sum(SPENT.map((x) => x[1]))
for (const other of [sum(PEOPLE.map((x) => x[2])), sum(USES.map((x) => x[1])), TEAMS[0][4]]) same(SUM, other)
const bytes = (gb) => (gb >= 1000 ? `${gb / 1000} TB` : `${gb} GB`)

const row = (name, about, size, on = false) => `<li><button${on ? ' aria-current="true"' : ''}><span class="tick">${on ? icon('check', 14) : ''}</span><span class="name">${name}</span><span class="muted small about">${about}</span><span class="muted small">${size}</span></button></li>`

const SCREENS = {
  overview: [1240, () => `<div class="company">
    <div class="top"><div class="card role">${icon('star', 20)}<div><b>Administrator</b><span>Creates teams with their managers, a budget and storage, and enters the prices of the AI</span></div></div></div>
    <div class="teams">${[['Brake systems', 312.4, 500, 640, 1000, ['Brake tests', 'Supplier ABS'], 6], ['Driver assistance', 861, 1000, 1700, 2000, ['ACC', 'Camera 2027', 'Truck fleet'], 14], ['Powertrain', 148.2, 400, 420, 1000, ['Cold starts', 'Gearbox'], 9]].map(([name, used, budget, gb, most, spaces, people]) => `
      <section class="card team"><h3>${icon('share', 18)} ${name}</h3>
        <dl><dt>People</dt><dd>${people}, with a manager who answers requests</dd>
        <dt>Workspaces</dt><dd>${spaces.map((x) => `<span class="tag">${x}</span>`).join(' ')}</dd>
        <dt>AI</dt><dd>${meter(used / budget)} ${euro(used)} of €${budget.toLocaleString('en-GB')}</dd>
        <dt>Storage</dt><dd>${meter(gb / most)} ${bytes(gb)} of ${bytes(most)}</dd></dl></section>`).join('')}</div>
    <div class="top two"><div class="card role">${icon('plus', 20)}<div><b>Visitor</b><span>Everyone in the company who signs in. Asks a team to join, and is a member from then on</span></div></div>
    <div class="card role">${icon('file', 20)}<div><b>My workspace</b><span>Everyone keeps a small private one. It belongs to the person, and to no team</span></div></div></div></div>`, '.company'],

  team: [1240, () => page('Ann Example', `
    <div class="files-head"><button>${icon('back')} All files</button><h2>Brake systems</h2><span class="muted">Cost center 4711</span><span class="spacer"></span><button>${icon('download')} Save as CSV</button><button>${icon('edit')} Settings</button><button class="primary">${icon('plus')} Add people</button></div>
    <section class="card asking"><h3>Asking to join</h3><ul><li><div>${avatar('Jonas Example')}<b>Jonas Example</b><span class="muted small">jonas@example.com, 22 Jan 2027</span><span class="spacer"></span><button class="primary">Add to the team</button><button>Decline</button></div><blockquote>I do the ABS tests on the new test track from February on.</blockquote></li></ul></section>
    <div class="tiles">${tile('AI this month', euro(SUM), SUM / 500, `of €500. About €417 by the end of January`)}${tile('Storage', '640 GB', 0.64, 'of 1 TB, in 1,284 recordings')}${tile('People', '6', null, '2 managers, 4 members')}${tile('Workspaces', '7', null, '5 for the whole team, 2 for chosen people')}</div>
    <div class="cards"><section class="card"><h3>AI cost per day</h3><p class="muted small">With the prices that the administrators have entered.</p>${days(SPENT, 40)}</section><section class="card"><h3>What it was used for</h3>${bars(USES)}<p class="muted small apart">Token of the team, 84 million tokens in 4,210 requests. 3 people also use an own token, which is not in these numbers.</p></section></div>
    <section><div class="files-head"><h3>People</h3><span class="muted">Each person can use €100 a month</span><span class="spacer"></span><button>Change the limit</button></div>
    ${table(['Name', 'Role in the team', 'AI this month', '>Last sign-in', ''], PEOPLE.map(([name, role, used, last]) => [`<b>${name}</b>${name === 'Ann Example' ? ' (you)' : ''}<div class="muted small">${name.split(' ')[0].toLowerCase()}@example.com</div>`, select(role), `${meter(used / 100)}${euro(used)} <span class="muted">of €100</span>`, last, name === 'Ann Example' ? '' : `<button class="icon-button">${icon('close')}</button>`]))}</section>`), '.files'],

  join: [760, () => `<div class="dialog"><header><h2>Join a team</h2><button class="icon-button">${icon('close')}</button></header><div class="body membership">
    <p>With a team you can share workspaces, keep recordings, and use the AI. Your files of today stay your own.</p>
    <label class="search">${icon('search')}<input placeholder="Search a team"></label>
    <ul class="choices">${TEAMS.map(([name, , managers, people], i) => `<li class="${i ? '' : 'on'}"><input type="radio" name="team"${i ? '' : ' checked'}><span><b>${name}</b><span class="muted small">${['Brakes, ABS and ESP', 'ACC, lane keeping and cameras', 'Engine, gearbox and battery', 'Recordings of the test benches'][i]}</span></span><span class="muted small right">${managers.replace(', ', ' and ')}<br>${people} people</span></li>`).join('')}</ul>
    <label>What do you need it for?<textarea rows="2">I do the ABS tests on the new test track from February on.</textarea></label>
    <footer><span class="muted small">The managers of Brake systems read your request and answer it.</span><button class="primary">Ask to join</button></footer></div></div>`, '.dialog'],

  workspaces: [1240, () => `<div class="files">${bar('Ann Example')}<main><div class="files-head"><div class="popup-anchor"><h2><button class="space-button" aria-expanded="true"><span class="name">Brake tests</span>${icon('down')}</button></h2><div class="popup" style="width:470px"><div class="space-menu">
    <ul class="pinned">${row(`${icon('pin', 14)}Examples`, 'For everyone, view only', '9 recordings')}</ul>
    <h3 class="of-team">Brake systems <a>Open the team</a></h3><ul>${row('Brake tests', 'Whole team', '412 recordings, 210 GB', true)}${row('Supplier ABS', 'Chosen people, 3', '96 recordings, 88 GB')}${row('Winter 2027', 'Whole team', '230 recordings, 145 GB')}</ul>
    <h3 class="of-team">Driver assistance <a>Open the team</a></h3><ul>${row('ACC', 'Whole team, view only', '640 recordings, 720 GB')}</ul>
    <h3>Only for me</h3><ul>${row('My workspace', '', '4 recordings, 1.2 GB')}</ul>
    <form><input placeholder="New workspace, for example a project">${select('Brake systems')}<button disabled>Create</button></form>
    <button class="trash-button">${icon('trash')} Recently deleted</button></div></div></div>
    <button>${icon('share')} Whole team</button><button>${icon('columns')} Databases</button><span class="spacer"></span><div class="usage"><span class="muted">Brake systems <b>640 GB</b> of 1 TB</span>${meter(0.64)}</div><button class="primary">${icon('upload')} Upload</button></div></main></div>`, 'menu'],

  limit: [700, () => `<div class="dialog"><header><h2>Your AI limit of January is used up</h2><button class="icon-button">${icon('close')}</button></header><div class="body membership">
    <p class="why">${icon('warning')}<span>You have used €100.40 of €100. The team Brake systems still has €187.60 of its budget.</span></p>
    <label>How much more do you need this month?<span class="inline">${select('€50')}</span></label>
    <label>What for?<textarea rows="2">Comparing the ABS faults of all winter drives</textarea></label>
    <footer><span class="muted small">Ann Example and David Example can answer. Then your question goes on.</span><button>Use my own token</button><button class="primary">Ask for more</button></footer></div></div>`, '.dialog'],

  administration: [1240, () => page('Ann Example', `
    <div class="files-head"><button>${icon('back')} All files</button><h2>Administration</h2><div class="segmented"><button>Server</button><button aria-pressed="true">Teams</button><button>People</button><button>Activity</button></div><span class="spacer"></span><button>${icon('download')} Costs as CSV</button><button class="primary">${icon('plus')} New team</button></div>
    <div class="tiles">${tile('AI of all teams, January', euro(sum(TEAMS.map((x) => x[4]))), sum(TEAMS.map((x) => x[4])) / sum(TEAMS.map((x) => x[5])), `of €${sum(TEAMS.map((x) => x[5])).toLocaleString('en-GB')}`)}${tile('Storage of all teams', `${bytes(sum(TEAMS.map((x) => x[6])))}`.replace('3.07', '3.1'), sum(TEAMS.map((x) => x[6])) / sum(TEAMS.map((x) => x[7])), `of ${bytes(sum(TEAMS.map((x) => x[7])))} that they may use`)}${tile('Teams', String(TEAMS.length), null, `${sum(TEAMS.map((x) => x[3])) - 1} people, one of them in two teams. 11 visitors`)}${tile('Without a manager', '0', null, 'Each team needs at least one')}</div>
    <section><div class="files-head"><h3>Teams</h3></div>${table(['Team', 'Managers', '>People', 'AI this month', 'Storage', ''], TEAMS.map(([name, center, managers, people, used, budget, gb, most]) => [`<b>${name}</b><div class="muted small">${center}</div>`, managers, people, budget ? `${meter(used / budget)}${euro(used)} <span class="muted">of €${budget.toLocaleString('en-GB')}</span>` : '<span class="muted">No AI</span>', `${meter(gb / most)}${bytes(gb)} <span class="muted">of ${bytes(most)}</span>`, '<button>Manage</button>']))}</section>
    <section><div class="files-head"><h3>AI models and prices</h3><span class="muted">For 1 million tokens. A new price counts from now on, and does not change what is counted already</span><span class="spacer"></span><button>${icon('plus')} Add a model</button></div>${table(['Model', 'For', '>Tokens sent', '>Tokens received', '>A question of the assistant, about', ''], [['<b>example-model-large</b>', 'All teams', '€3.00', '€15.00', '€0.74', '<button>Change</button>'], ['<b>example-model-small</b>', 'All teams', '€0.25', '€1.25', '€0.06', '<button>Change</button>'], ['<b>own-server-model</b>', 'All teams', '€0.00', '€0.00', '€0.00', '<button>Change</button>']])}</section>`), '.files'],
}

const MORE = `
  body { height: auto; overflow: visible; background: var(--chrome); }
  .files { height: auto; overflow: visible; }
  .who { border-color: transparent; background: none; }
  .apart { margin: 14px 0 0; }
  .report-table select { min-width: 110px; }
  .dialog { width: 680px; margin: 24px auto; background: var(--chrome); border: 1px solid var(--text-2); border-radius: 8px; box-shadow: 0 12px 40px rgb(20 27 34 / 22%); }
  .dialog > header { display: flex; align-items: center; padding: 14px 16px 10px; border-bottom: 1px solid var(--line); }
  .dialog > header h2 { flex: 1; font-size: 18px; }
  .dialog .body { padding: 16px; }
  .dialog p { margin: 0; }
  .dialog .search { display: flex; }
  .who .avatar { width: 24px; height: 24px; background: var(--on); }
  .dialog textarea { width: 100%; }
  .choices { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
  .choices li { display: flex; align-items: center; gap: 12px; padding: 9px 12px; background: var(--plot); border: 1px solid var(--line); border-radius: 6px; }
  .choices li.on { border-color: var(--on); box-shadow: inset 0 0 0 1px var(--on); }
  .choices li > span:first-of-type { display: grid; flex: 1; }
  .choices .right { text-align: right; }
  .space-menu .of-team { display: flex; }
  .of-team a { margin-left: auto; font-weight: 500; color: var(--on-text); }
  .usage { display: grid; gap: 4px; }
  .usage .meter { width: 190px; }
  .company { display: grid; gap: 18px; width: 1200px; padding: 20px; }
  .company .top { display: flex; justify-content: center; gap: 18px; }
  .company .role { display: flex; align-items: center; gap: 14px; width: 660px; }
  .company .two .role { width: 50%; }
  .company .role > svg { flex: none; color: var(--on-text); }
  .company .role div { display: grid; }
  .company .role b { font-size: 17px; }
  .company .teams { display: grid; grid-template-columns: repeat(3, 1fr); gap: 18px; padding: 18px; border: 2px dashed var(--edge); border-radius: 10px; }
  .company h3 { display: flex; align-items: center; gap: 8px; margin: 0 0 10px; font-size: 18px; color: var(--on-text); }
  .company dl { display: grid; grid-template-columns: 82px 1fr; gap: 9px 8px; margin: 0; }
  .company dt { color: var(--text-2); }
  .company dd { margin: 0; }
`
const url = (...path) => pathToFileURL(join(FRONTEND, ...path)).href
const fonts = ['barlow-semi-condensed/400', 'barlow-semi-condensed/500', 'barlow-semi-condensed/600', 'michroma/latin-400'].map((x) => `<link rel="stylesheet" href="${url('node_modules', '@fontsource', `${x}.css`)}">`).join('')

for (const text of new Set(readFileSync(import.meta.filename, 'utf8').matchAll(/icon\('(\w+)'/g).map((x) => x[1]))) if (!ICONS[text]) throw new Error(`There is no icon ${text}`)
const wanted = process.argv.slice(2)
const browser = await chromium.launch()
const file = join(HERE, 'teams.tmp.html')
try {
  for (const [name, [width, content, part]] of Object.entries(SCREENS)) {
    if (wanted.length && !wanted.includes(name)) continue
    writeFileSync(file, `<!doctype html><html lang="en" data-theme="light"><meta charset="utf-8">${fonts}<link rel="stylesheet" href="${url('src', 'styles.css')}"><style>${MORE}</style><body>${content()}</body></html>`)
    const tab = await browser.newPage({ viewport: { width, height: 620 }, deviceScaleFactor: 2 })
    await tab.goto(pathToFileURL(file).href)
    await tab.evaluate(() => document.fonts.ready)
    const path = join(HERE, '..', 'pictures', `teams-${name}.png`)
    if (part === 'menu') await tab.screenshot({ path, clip: { x: 0, y: 0, width, height: 580 } })
    else if (part === '.dialog') {
      const { height } = await tab.locator(part).boundingBox()
      await tab.screenshot({ path, clip: { x: 0, y: 0, width, height: height + 48 }, fullPage: true })
    } else await tab.locator(part).screenshot({ path })
    await tab.close()
  }
} finally {
  await browser.close()
  rmSync(file, { force: true })
}
