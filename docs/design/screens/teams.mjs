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

// ------------------------------------------------------------------ what is in the pictures

const SPENT = [[4, 12.4], [5, 18.2], [6, 24.6], [7, 20.1], [8, 9.8], [11, 26.3], [12, 31.7], [13, 22.5], [14, 17.9], [15, 14.2], [18, 28.4], [19, 35.6], [20, 21.3], [21, 16.9], [22, 12.5]]
const PEOPLE = [['Ann Example', 'Manager', 98.2, '22 Jan 2027'], ['Bob Example', 'Member', 74.1, '22 Jan 2027'], ['Carla Example', 'Member', 58.4, '21 Jan 2027'], ['David Example', 'Manager', 46.3, '22 Jan 2027'], ['Emma Example', 'Member', 35.4, '19 Jan 2027'], ['Farid Example', 'Member', 0, '11 Jan 2027']]
const USES = [['AI Assistant', 281.1], ['Search in the signal list', 22.3], ['Signals of the vehicle view', 9]]
/** The price list: one subscription for each person, with some AI and storage in it. What a team uses more is charged too. */
const PRICE = { seat: 25, own: 35, ai: 10, gb: 100, perGb: 0.1 }
// `paid`: one person is in two teams, and only the first one pays the subscription
const TEAMS = [
  { name: 'Brake systems', center: 4711, managers: ['Ann Example', 'David Example'], people: 6, paid: 6, ai: 312.4, gb: 640, mostGb: 1000, service: 200, budget: 800 },
  { name: 'Driver assistance', center: 4720, managers: ['Grace Example'], people: 14, paid: 13, ai: 861, gb: 1700, mostGb: 2000, service: 0, budget: 1300 },
  { name: 'Powertrain', center: 4802, managers: ['Henry Example'], people: 9, paid: 9, ai: 148.2, gb: 420, mostGb: 1000, service: 120, budget: 600 },
  { name: 'Test bench', center: 4810, managers: ['Ines Example'], people: 4, paid: 4, ai: 0, gb: 310, mostGb: 500, service: 0, budget: 200 },
].map((t) => {
  const seats = t.paid * PRICE.seat, more = Math.max(0, t.ai - t.paid * PRICE.ai), space = Math.max(0, t.gb - t.paid * PRICE.gb) * PRICE.perGb
  return { ...t, seats, more, space, total: seats + more + space + t.service }
})
const OWN = 3 // people with an own subscription
const sum = (list) => list.reduce((a, b) => a + b, 0)
const same = (a, b) => { if (Math.abs(a - b) > 0.001) throw new Error(`The numbers do not fit: ${a} and ${b}`) }
const SUM = sum(SPENT.map((x) => x[1]))
for (const other of [sum(PEOPLE.map((x) => x[2])), sum(USES.map((x) => x[1])), TEAMS[0].ai]) same(SUM, other)
const BRAKES = TEAMS[0]
const all = (key) => sum(TEAMS.map((t) => t[key]))
const INCOME = [['Subscriptions', all('seats') + OWN * PRICE.own], ['AI', all('more')], ['Storage', all('space')], ['Services', all('service')]]
same(sum(INCOME.map((x) => x[1])), all('total') + OWN * PRICE.own)
const whole = (x) => `€${x.toLocaleString('en-GB')}`
const bytes = (gb) => (gb >= 1000 ? `${gb / 1000} TB` : `${gb} GB`)

const tabs = (on) => `<div class="segmented">${['Server', 'Costs', 'Prices', 'People', 'Activity'].map((x) => `<button${x === on ? ' aria-pressed="true"' : ''}>${x}</button>`).join('')}</div>`
const row = (name, about, size, on = false) => `<li><button${on ? ' aria-current="true"' : ''}><span class="tick">${on ? icon('check', 14) : ''}</span><span class="name">${name}</span><span class="muted small about">${about}</span><span class="muted small">${size}</span></button></li>`

const SCREENS = {
  overview: [1240, () => `<div class="company">
    <div class="top"><div class="card role">${icon('star', 20)}<div><b>Development team</b><span>Runs Meadas. Makes the price list, creates teams, and charges their budgets each month</span></div></div></div>
    <div class="teams">${TEAMS.slice(0, 3).map((t, i) => `
      <section class="card team"><h3>${icon('share', 18)} ${t.name}</h3>
        <dl><dt>People</dt><dd>${t.people}, with a manager who answers requests</dd>
        <dt>Workspaces</dt><dd>${[['Brake tests', 'Supplier ABS'], ['ACC', 'Camera 2027', 'Truck fleet'], ['Cold starts', 'Gearbox']][i].map((x) => `<span class="tag">${x}</span>`).join(' ')}</dd>
        <dt>Storage</dt><dd>${meter(t.gb / t.mostGb)} ${bytes(t.gb)} of ${bytes(t.mostGb)}</dd>
        <dt>Budget</dt><dd>${meter(t.total / t.budget)} ${euro(t.total)} of ${whole(t.budget)}</dd></dl>
        <p>Pays the subscriptions, AI, storage and services</p></section>`).join('')}</div>
    <div class="top two"><div class="card role">${icon('plus', 20)}<div><b>Free</b><span>Everyone in the company who signs in. Can join a team, or take an own subscription</span></div></div>
    <div class="card role">${icon('pin', 20)}<div><b>Own subscription</b><span>For a person without a team. Charged to the cost center of this person</span></div></div></div></div>`, '.company'],

  plans: [1000, () => `<div class="dialog wide"><header><h2>Your subscription</h2><button class="icon-button">${icon('close')}</button></header><div class="body membership">
    <div class="ways">${[['Free', '€0', 'You have this now', ['5 GB of storage', '10 signals at once', 'Open what others share'], ['AI and assistant', 'Share and keep recordings'], ''],
      ['Covered by a team', '€0 for you', `The team pays ${whole(PRICE.seat)} a month from its budget`, ['Workspaces of the team', `${PRICE.gb} GB more for the team`, 'AI and assistant, from the budget of the team', 'Share and keep recordings'], [], '<button class="primary">Join a team</button>'],
      ['Own subscription', `${whole(PRICE.own)} a month`, 'For your cost center', ['50 GB of storage', `AI and assistant, ${whole(PRICE.ai)} a month`, 'Share and keep recordings'], ['Workspaces of a team'], '<button>Subscribe</button>']]
    .map(([name, price, about, yes, no, button], i) => `<section class="card${i === 1 ? ' best' : ''}"><h3>${name}</h3><b class="price">${price}</b><span class="muted small">${about}</span><ul>${yes.map((x) => `<li>${icon('check', 15)}<span>${x}</span></li>`).join('')}${no.map((x) => `<li class="without">${icon('close', 15)}<span>${x}</span></li>`).join('')}</ul>${button || '<span class="tag">You now</span>'}</section>`).join('')}</div>
    <p class="muted small">You can change it at any time. When a subscription ends, nothing is deleted: you can still open and download everything.</p></div></div>`, '.dialog'],

  team: [1240, () => page('Ann Example', `
    <div class="files-head"><button>${icon('back')} All files</button><h2>Brake systems</h2><span class="muted">Cost center 4711</span><span class="spacer"></span><button>${icon('download')} Save as CSV</button><button>${icon('edit')} Settings</button><button class="primary">${icon('plus')} Add people</button></div>
    <section class="card asking"><h3>To answer</h3><ul><li><div>${avatar('Jonas Example')}<b>Jonas Example</b><span class="muted small">jonas@example.com, 22 Jan 2027</span><span class="spacer"></span><button class="primary">Add to the team</button><button>Decline</button></div><blockquote>I do the ABS tests on the new test track from February on.</blockquote></li>
      <li><div>${avatar('Meadas Team')}<b>Development team</b><span class="muted small">wants to charge ${euro(90)} once, 21 Jan 2027</span><span class="spacer"></span><button class="primary">Accept ${euro(90)}</button><button>Decline</button></div><blockquote>Import of 300 old recordings from your file server, as you have asked in the feedback #48.</blockquote></li></ul></section>
    <div class="tiles">${tile('Cost this month', euro(BRAKES.total), BRAKES.total / BRAKES.budget, `of ${whole(BRAKES.budget)}. About €711 by the end of January`)}${tile('Storage', '640 GB', 0.64, 'of 1 TB, in 1,284 recordings')}${tile('People', '6', null, '2 managers, 4 members')}${tile('Workspaces', '7', null, '5 for the whole team, 2 for chosen people')}</div>
    <div class="cards"><section class="card"><h3>What January costs</h3><p class="muted small">So far. After the end of the month, it is charged to the cost center 4711.</p><table class="bill">${[
      ['Subscriptions', `${BRAKES.paid} people, ${whole(PRICE.seat)} each`, BRAKES.seats], ['AI', `${euro(BRAKES.ai)} used, ${whole(BRAKES.paid * PRICE.ai)} are in the subscriptions`, BRAKES.more],
      ['Storage', `640 GB used, ${BRAKES.paid * PRICE.gb} GB are in the subscriptions`, BRAKES.space], ['Services', 'Decoder for the ABS of a supplier', BRAKES.service]].map(([a, b, c]) => `<tr><td><b>${a}</b><div class="muted small">${b}</div></td><td class="right">${euro(c)}</td></tr>`).join('')}
      <tr class="sum"><td><b>Together</b></td><td class="right"><b>${euro(BRAKES.total)}</b></td></tr></table></section><section class="card"><h3>AI used per day</h3><p class="muted small">${USES.map(([name, v]) => `${name} ${euro(v)}`).join(' · ')}</p>${days(SPENT, 40)}</section></div>
    <section><div class="files-head"><h3>People</h3><span class="muted">Each person can use AI for €100 a month</span><span class="spacer"></span><button>Change the limit</button></div>
    ${table(['Name', 'Role in the team', 'AI this month', '>Last sign-in', ''], PEOPLE.map(([name, role, used, last]) => [`<b>${name}</b>${name === 'Ann Example' ? ' (you)' : ''}<div class="muted small">${name.split(' ')[0].toLowerCase()}@example.com</div>`, select(role), `${meter(used / 100)}${euro(used)} <span class="muted">of €100</span>`, last, name === 'Ann Example' ? '' : `<button class="icon-button">${icon('close')}</button>`]))}</section>`), '.files'],

  join: [760, () => `<div class="dialog"><header><h2>Join a team</h2><button class="icon-button">${icon('close')}</button></header><div class="body membership">
    <p>The team covers your subscription from its budget. Your files of today stay your own.</p>
    <label class="search">${icon('search')}<input placeholder="Search a team"></label>
    <ul class="choices">${TEAMS.map(({ name, managers, people }, i) => `<li class="${i ? '' : 'on'}"><input type="radio" name="team"${i ? '' : ' checked'}><span><b>${name}</b><span class="muted small">${['Brakes, ABS and ESP', 'ACC, lane keeping and cameras', 'Engine, gearbox and battery', 'Recordings of the test benches'][i]}</span></span><span class="muted small right">${managers.join(' and ')}<br>${people} people</span></li>`).join('')}</ul>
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
    <p class="why">${icon('warning')}<span>You have used €100.40 of €100. The team Brake systems still has ${euro(BRAKES.budget - BRAKES.total - 2.2)} of its budget.</span></p>
    <label>How much more do you need this month?<span class="inline">${select('€50')}</span></label>
    <label>What for?<textarea rows="2">Comparing the ABS faults of all winter drives</textarea></label>
    <footer><span class="muted small">Ann Example and David Example can answer. Then your question goes on.</span><button>Use my own token</button><button class="primary">Ask for more</button></footer></div></div>`, '.dialog'],

  administration: [1240, () => page('Ann Example', `
    <div class="files-head"><button>${icon('back')} All files</button><h2>Administration</h2>${tabs('Costs')}<span class="spacer"></span><button>${icon('download')} For finance, as CSV</button><button class="primary">${icon('plus')} Charge a service</button></div>
    <section class="card closing"><div><b>December 2026 is ready to be charged</b><span class="muted">4 teams and 3 own subscriptions, ${euro(2187.35)}. Nobody has objected.</span></div><span class="spacer"></span><button>Look at it</button><button class="primary">Charge December</button></section>
    <div class="tiles">${INCOME.map(([name, v], i) => tile(name, euro(v), null, [`${all('paid') + OWN} people`, 'What is more than in the subscriptions', 'What is more than in the subscriptions', '2, both accepted by the managers'][i])).join('')}</div>
    <section><div class="files-head"><h3>January 2027, so far</h3><span class="muted">${euro(all('total') + OWN * PRICE.own)} together</span></div>${table(['Who pays', '>People', '>Subscriptions', '>AI', '>Storage', '>Services', '>Together', 'Budget', ''], [...TEAMS.map((t) => [`<b>${t.name}</b><div class="muted small">Cost center ${t.center}</div>`, t.people + (t.paid < t.people ? `<div class="muted small">${t.paid} paid here</div>` : ''), euro(t.seats), euro(t.more), euro(t.space), euro(t.service), `<b>${euro(t.total)}</b>`, `${meter(t.total / t.budget)}<span class="muted">${whole(t.budget)}</span>`, '<button>Manage</button>']), [`<b>Own subscriptions</b><div class="muted small">Each with its own cost center</div>`, OWN, euro(OWN * PRICE.own), euro(0), euro(0), euro(0), `<b>${euro(OWN * PRICE.own)}</b>`, '', '<button>Show</button>']])}</section>`), '.files'],

  prices: [1240, () => page('Ann Example', `
    <div class="files-head"><button>${icon('back')} All files</button><h2>Administration</h2>${tabs('Prices')}<span class="spacer"></span><span class="muted">In euro. Valid since 1 Jan 2027</span><button class="primary">${icon('edit')} New prices from 1 February</button></div>
    <section><div class="files-head"><h3>Subscriptions</h3><span class="muted">For one person and one month</span></div>${table(['', 'Free', 'Own subscription', 'Covered by a team'], [
      ['<b>Price</b>', whole(0), whole(PRICE.own), whole(PRICE.seat)], ['<b>AI in it</b>', 'No AI', `${whole(PRICE.ai)} a month`, `${whole(PRICE.ai)} a month, for the whole team together`], ['<b>Storage in it</b>', '5 GB', '50 GB', `${PRICE.gb} GB, for the whole team together`], ['<b>Who pays</b>', 'Nobody', 'The cost center of the person', 'The budget of the team']])}</section>
    <section><div class="files-head"><h3>What is used more</h3></div>${table(['What', '>Price', 'Counted'], [['<b>Storage</b>', `${euro(PRICE.perGb)} for each GB`, 'The highest of the month'], ['<b>AI</b>', 'By the model, see below', 'Each request, with the price of this moment'], ['<b>Services of the development team</b>', 'An amount for each one', 'Only after the manager of the team has accepted it']])}</section>
    <section><div class="files-head"><h3>AI models</h3><span class="muted">For 1 million tokens</span><span class="spacer"></span><button>${icon('plus')} Add a model</button></div>${table(['Model', '>Tokens sent', '>Tokens received', '>A question of the assistant, about', ''], [['<b>example-model-large</b>', '€3.00', '€15.00', '€0.74', '<button>Change</button>'], ['<b>example-model-small</b>', '€0.25', '€1.25', '€0.06', '<button>Change</button>'], ['<b>own-server-model</b>', '€0.00', '€0.00', '€0.00', '<button>Change</button>']])}</section>`), '.files'],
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
  .dialog.wide { width: 940px; }
  .ways { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
  .ways section { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }
  .ways .best { border-color: var(--on); box-shadow: inset 0 0 0 1px var(--on); }
  .ways h3 { margin: 0; font-size: 16px; }
  .ways .price { font-size: 24px; line-height: 1.3; }
  .ways ul { display: grid; gap: 7px; flex: 1; align-content: start; margin: 12px 0 16px; padding: 0; list-style: none; }
  .ways li { display: flex; gap: 8px; }
  .ways li svg { flex: none; margin-top: 2px; color: var(--good); }
  .ways .without, .ways .without svg { color: var(--text-2); }
  .ways button { width: 100%; justify-content: center; }
  .bill { width: 100%; border-collapse: collapse; }
  .bill td { padding: 7px 0; border-top: 1px solid var(--grid); }
  .bill tr:first-child td { border-top: 0; }
  .bill b { font-weight: 600; }
  .bill .right { text-align: right; }
  .bill .sum td { border-top: 1px solid var(--edge); font-size: 16px; }
  .closing { display: flex; align-items: center; gap: 10px; }
  .closing > div { display: grid; }
  .closing b { font-weight: 600; }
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
  .company section p { margin: 12px 0 0; padding-top: 10px; border-top: 1px solid var(--grid); color: var(--text-2); }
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
