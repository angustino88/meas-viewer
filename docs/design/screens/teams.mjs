/**
 * Draws the pictures of docs/design/teams.md: two diagrams, and screens as they were designed, with the styles, the fonts and the icons of the tool.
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
/** The price list: a subscription for each person, with storage in it. More storage, the AI with the token of Meadas, and services come on top. */
const PRICE = { seat: 25, gb: 100, perGb: 0.1 }
const TEAMS = [
  { name: 'Brake systems', center: 4711, managers: ['Ann Example', 'David Example'], people: 6, token: 'meadas', ai: 312.4, gb: 640, mostGb: 1000, service: 200, budget: 900 },
  { name: 'Driver assistance', center: 4720, managers: ['Grace Example'], people: 14, token: 'team', ai: 0, gb: 1700, mostGb: 2000, service: 0, budget: 500 },
  { name: 'Powertrain', center: 4802, managers: ['Henry Example'], people: 9, token: 'own', ai: 0, gb: 420, mostGb: 1000, service: 120, budget: 400 },
  { name: 'Test bench', center: 4810, managers: ['Ines Example'], people: 4, token: 'meadas', ai: 48.2, gb: 310, mostGb: 500, service: 0, budget: 250 },
].map((t) => {
  const seats = t.people * PRICE.seat, space = Math.max(0, t.gb - t.people * PRICE.gb) * PRICE.perGb
  return { ...t, seats, space, total: seats + t.ai + space + t.service }
})
/** The bill of December, for five people */
const MODELS = [['example-model-large', 80, 3, 2, 15], ['example-model-small', 60, 0.25, 1.72, 1.25]].map(([name, sent, a, received, b]) => ({ name, sent, received, cost: sent * a + received * b }))
const DECEMBER = [['Subscriptions', `5 people, €${PRICE.seat} each`, 5 * PRICE.seat], ...MODELS.map((m) => [`AI, ${m.name}`, `${m.sent} million tokens sent, ${m.received} million received`, m.cost]), ['Storage', '520 GB at most, 500 GB are in the subscriptions', 20 * PRICE.perGb], ['Services', 'None', 0]]
const sum = (list) => list.reduce((a, b) => a + b, 0)
const same = (a, b) => { if (Math.abs(a - b) > 0.001) throw new Error(`The numbers do not fit: ${a} and ${b}`) }
const SUM = sum(SPENT.map((x) => x[1]))
for (const other of [sum(PEOPLE.map((x) => x[2])), sum(USES.map((x) => x[1])), TEAMS[0].ai]) same(SUM, other)
const BRAKES = TEAMS[0]
const all = (key) => sum(TEAMS.map((t) => t[key]))
const INCOME = [['Subscriptions', all('seats')], ['AI', all('ai')], ['Storage', all('space')], ['Services', all('service')]]
same(sum(INCOME.map((x) => x[1])), all('total'))
const whole = (x) => `€${x.toLocaleString('en-GB')}`

const tabs = (on) => `<div class="segmented">${['Server', 'Costs', 'Prices', 'People', 'Activity'].map((x) => `<button${x === on ? ' aria-pressed="true"' : ''}>${x}</button>`).join('')}</div>`
const row = (name, about, size, on = false) => `<li><button${on ? ' aria-current="true"' : ''}><span class="tick">${on ? icon('check', 14) : ''}</span><span class="name">${name}</span><span class="muted small about">${about}</span><span class="muted small">${size}</span></button></li>`

// ------------------------------------------------------------------ the two diagrams

const chips = (...list) => list.map((x) => `<span class="chip">${x}</span>`).join('')
const lines = (height, d) => `<svg class="lines" width="1160" height="${height}"><path d="${d}"/></svg>`
const person = (letters, kind, name, about) => `<div class="seat"><span class="circle ${kind}">${letters}</span><div><b>${name}</b><span class="muted">${about}</span></div></div>`
const facts = (list) => `<dl>${list.map(([name, x]) => `<dt>${name}</dt><dd>${x}</dd>`).join('')}</dl>`
const USED = { meadas: 'Meadas token, billed', team: 'Team token, not billed', own: 'Personal tokens, not billed' }
/** With a second manager, with a proxy, and without one */
function teamBox(x, i) {
  const second = [['DE', '', 'Manager', 'A team can have several'], ['BK', 'proxy', 'Proxy', 'Decides on requests while the manager is away'], ['–', 'proxy', 'Proxy', 'Optional']][i]
  const others = x.people - (i === 2 ? 1 : 2)
  return `<div class="box"><h3 class="of">${icon('share', 20)}${x.name}</h3>${person(initials(x.managers[0]), '', 'Manager', 'Decides on requests, costs and limits')}${person(...second)}${person(`+${others}`, 'member', 'Members', 'Work in the workspaces, ask the AI')}
    ${facts([['Workspaces', chips(...[['Brake tests', 'Supplier ABS'], ['ACC', 'Camera 2027'], ['Cold starts', 'Gearbox']][i])], ['AI token', USED[x.token]], ['Cost center', `<b>${x.center}</b>, one bill per month`]])}</div>`
}
const way = (name, about) => `<div><svg class="up" width="22" height="66"><path d="M11 66V3M3 12 11 3l8 9"/></svg><div><b>${name}</b><span class="muted">${about}</span></div></div>`
const cost = (sign, name, how, example, amount) => `<div class="box"><h3>${icon(sign, 20)}${name}</h3><p>${how}</p><span class="muted">${example}</span><b class="amount">${euro(amount)}</b></div>`
const token = (name, from, paid, billed = false) => `<div class="box${billed ? ' on' : ''}"><h3>${icon('lock', 20)}${name}<span class="chip">${billed ? 'Billed' : 'Not billed'}</span></h3>${facts([['Provided by', from], ['Paid by', paid]])}</div>`

const SCREENS = {
  overview: [1240, () => `<div class="drawing"><h1>Team organization</h1><p class="sub">Each person is in one team at a time, or in no team. All names are examples.</p>
    <div class="box wide">${icon('star', 28)}<div><h3>Administrators: the development team</h3>${chips('Confirm new teams', 'Set the prices', 'Set the storage of each team', 'Charge the bills')}</div></div>
    ${lines(44, 'M580 0V44M190 44V22H970V44')}
    <div class="three">${TEAMS.slice(0, 3).map(teamBox).join('')}</div>
    <div class="ways">${way('Join a team', 'A manager or proxy approves')}${way('Create a team with a name and cost center', 'An administrator confirms, and you become its manager')}</div>
    <div class="box wide">${icon('home', 28)}<div><h3>Free: everyone without a team</h3>${chips('My workspace, 5 GB', 'Workspaces shared by others', 'No AI', 'No costs')}</div></div></div>`, '.drawing'],
  costs: [1240, () => `<div class="drawing"><h1>What a team pays</h1><p class="sub">Nothing is billed until an administrator sets the prices. All amounts are examples.</p>
    <h2>1. Costs of a month</h2>
    <div class="sum">${[
      cost('share', 'Subscriptions', 'People in the team × price&nbsp;per&nbsp;person', `${BRAKES.people} people × ${euro(PRICE.seat)}`, BRAKES.seats),
      cost('spark', 'AI', 'Tokens used × price of the model, only with the Meadas token', 'All questions of the month', BRAKES.ai),
      cost('stack', 'Storage', `Only what exceeds the included ${PRICE.gb}&nbsp;GB per person, on the peak day`, `${BRAKES.gb} − ${BRAKES.people * PRICE.gb} = ${BRAKES.gb - BRAKES.people * PRICE.gb} GB × ${euro(PRICE.perGb)}`, BRAKES.space),
      cost('code', 'Services', 'Extra work of the development team, only after approval', 'Decoder for a supplier', BRAKES.service),
    ].join('<i>+</i>')}</div>
    ${lines(34, 'M130 0V14H1030V0M428 0V14M732 0V14M580 14V32M573 25l7 7 7-7')}
    <div class="box total">${icon('ticket', 26)}<div><h3>One bill per month</h3><span class="muted">Charged to the cost center of the team</span></div><b class="amount">${euro(BRAKES.total)}</b></div>
    <p class="sub note">A manager can set a monthly limit for the team and an AI limit for each person. Managers are notified at 80% and 100% of the team limit.</p>
    <h2>2. Which AI token is billed</h2>
    <div class="three">${token('Personal token', 'The member', 'Account of the member')}${token('Team token', 'A manager', 'AI contract of the team')}${token('Meadas token', 'Development team', 'The team, on the bill', true)}</div>
    <h2>3. From usage to the cost center</h2>
    <ol>${[['During the month', 'The team page shows<br>the costs and a forecast'], ['1st of the next month', 'The managers<br>receive the bill'], ['5 working days', 'A manager can object.<br>An administrator responds'], ['Charge', 'An administrator<br>charges the month'], ['Finance department', 'CSV file with cost centers<br>and amounts']].map(([name, about]) => `<li><b>${name}</b><span class="muted">${about}</span></li>`).join('')}</ol></div>`, '.drawing'],
  plans: [780, () => `<div class="dialog wide"><header><h2>Your subscription</h2><button class="icon-button">${icon('close')}</button></header><div class="body team-window">
    <div class="ways">${[['Free', '€0', 'You have this now', ['5 GB of storage', '10 signals at once', 'Open what others share'], ['AI and assistant', 'Share and keep recordings'], ''],
      ['Team', '€0 for you', `Your team pays ${whole(PRICE.seat)} a month for you`, ['Workspaces of the team', `${PRICE.gb} GB more for the team`, 'AI and assistant', 'Share and keep recordings'], [], '<button class="primary">Join a team</button><button>Create a team</button>']]
    .map(([name, price, about, yes, no, buttons], i) => `<section class="card${i ? ' best' : ''}"><h3>${name}</h3><b class="price">${price}</b><span class="muted small">${about}</span><ul>${yes.map((x) => `<li>${icon('check', 15)}<span>${x}</span></li>`).join('')}${no.map((x) => `<li class="without">${icon('close', 15)}<span>${x}</span></li>`).join('')}</ul>${buttons ? `<div class="two-buttons">${buttons}</div>` : '<span class="tag">You now</span>'}</section>`).join('')}</div>
    <p class="muted small">You can be in one team at a time. When you leave it, nothing is deleted, and you are free again.</p></div></div>`, '.dialog'],

  create: [760, () => `<div class="dialog"><header><h2>Create a team</h2><button class="icon-button">${icon('close')}</button></header><div class="body team-window">
    <div class="pair"><label>Name<input value="Chassis"></label><label>Cost center<input value="4830"></label></div>
    <label>Description<input value="Springs, dampers and steering"></label>
    <label>Most that a month may cost<span class="inline"><input value="€500" style="width:110px"><span class="muted small">About ${whole(4 * PRICE.seat)} for 4 people, without the AI</span></span></label>
    <div><b class="ask">Which token does the AI use?</b><ul class="choices">${[['Token of the team', 'You have a contract with an AI. Nothing of it is on the bill', ''], ['Own tokens of the members', 'Each person enters one. Nothing of it is on the bill', ''], ['Token of Meadas', 'For teams without a token. What you use is on the monthly bill', 'See the prices']].map(([a, b, c], i) => `<li class="${i ? '' : 'on'}"><input type="radio" name="token"${i ? '' : ' checked'}><span><b>${a}</b><span class="muted small">${b}</span></span>${c ? `<a>${c}</a>` : ''}</li>`).join('')}</ul></div>
    <footer><span class="muted small">The development team confirms it. You can change everything later in the settings.</span><button class="primary">Create team</button></footer></div></div>`, '.dialog'],

  bill: [1240, () => page('Ann Example', `
    <div class="files-head"><button>${icon('back')} Brake systems</button><h2>Bill of December 2026</h2><span class="tag">You can object until 8 Jan 2027</span><span class="spacer"></span><button>${icon('download')} Save as CSV</button><button>Object</button></div>
    <div class="cards billing"><section class="card"><h3>To cost center 4711</h3><p class="muted small">Brake systems. From the development team of Meadas, 1 Jan 2027</p><table class="bill">${DECEMBER.map(([a, b, c]) => `<tr><td><b>${a}</b><div class="muted small">${b}</div></td><td class="right">${euro(c)}</td></tr>`).join('')}
      <tr class="sum"><td><b>Together</b></td><td class="right"><b>${euro(sum(DECEMBER.map((x) => x[2])))}</b></td></tr></table></section>
    <section class="card"><h3>All bills</h3>${table(['Month', 'Cost center', 'State', '>Together'], [['<b>December 2026</b>', 4711, 'Can be checked', euro(sum(DECEMBER.map((x) => x[2])))], ['November 2026', 4711, 'Charged, 9 Dec 2026', euro(356.8)], ['October 2026', 4655, 'Charged, 9 Nov 2026', euro(298.45)]])}<p class="muted small apart">The cost center was changed from 4655 to 4711 on 12 Nov 2026, by Ann Example.</p></section></div>`), '.files'],

  team: [1240, () => page('Ann Example', `
    <div class="files-head"><button>${icon('back')} All files</button><h2>Brake systems</h2><span class="muted">Cost center 4711</span><span class="spacer"></span><button>${icon('file')} Bills</button><button>${icon('edit')} Settings</button><button class="primary">${icon('plus')} Add people</button></div>
    <section class="card asking"><div class="files-head"><h3>To answer</h3><span class="spacer"></span><span class="muted small">Bob Example answers for you from 25 Jan to 5 Feb 2027</span><button>Change the proxy</button></div><ul><li><div>${avatar('Jonas Example')}<b>Jonas Example</b><span class="muted small">jonas@example.com, 22 Jan 2027</span><span class="spacer"></span><button class="primary">Approve</button><button>Decline</button></div><blockquote>I do the ABS tests on the new test track from February on.</blockquote></li>
      <li><div>${avatar('Meadas Team')}<b>Development team</b><span class="muted small">wants to charge ${euro(90)} once, 21 Jan 2027</span><span class="spacer"></span><button class="primary">Accept ${euro(90)}</button><button>Decline</button></div><blockquote>Import of 300 old recordings from your file server, as you have asked in the feedback #48.</blockquote></li></ul></section>
    <div class="tiles">${tile('Cost this month', euro(BRAKES.total), BRAKES.total / BRAKES.budget, `of ${whole(BRAKES.budget)}. About ${whole(Math.round(BRAKES.total + BRAKES.ai / 15 * 5))} by the end of January`)}${tile('Storage', '640 GB', 0.64, 'of 1 TB, in 1,284 recordings')}${tile('People', '6', null, '2 managers, 4 members')}${tile('Workspaces', '7', null, '5 for the whole team, 2 for chosen people')}</div>
    <div class="cards"><section class="card"><h3>What January costs</h3><p class="muted small">So far. The bill comes on 1 February, to cost center 4711.</p><table class="bill">${[
      ['Subscriptions', `${BRAKES.people} people, ${whole(PRICE.seat)} each`, BRAKES.seats], ['AI', 'With the token of Meadas', BRAKES.ai],
      ['Storage', `640 GB used, ${BRAKES.people * PRICE.gb} GB are in the subscriptions`, BRAKES.space], ['Services', 'Decoder for the ABS of a supplier', BRAKES.service]].map(([a, b, c]) => `<tr><td><b>${a}</b><div class="muted small">${b}</div></td><td class="right">${euro(c)}</td></tr>`).join('')}
      <tr class="sum"><td><b>Together</b></td><td class="right"><b>${euro(BRAKES.total)}</b></td></tr></table></section><section class="card"><h3>AI used per day</h3><p class="muted small">${USES.map(([name, v]) => `${name} ${euro(v)}`).join(' · ')}</p>${days(SPENT, 40)}</section></div>
    <section><div class="files-head"><h3>People</h3><span class="muted">Each person can use AI for €100 a month</span><span class="spacer"></span><button>Change the limit</button></div>
    ${table(['Name', 'Role', 'AI this month', '>Last sign-in', ''], PEOPLE.map(([name, role, used, last]) => [`<b>${name}</b>${name === 'Ann Example' ? ' (you)' : name === 'Bob Example' ? ' <span class="tag">Proxy from 25 Jan</span>' : ''}<div class="muted small">${name.split(' ')[0].toLowerCase()}@example.com</div>`, select(role), `${meter(used / 100)}${euro(used)} <span class="muted">of €100</span>`, last, name === 'Ann Example' ? '' : `<button class="icon-button">${icon('close')}</button>`]))}</section>`), '.files'],

  join: [760, () => `<div class="dialog"><header><h2>Join a team</h2><button class="icon-button">${icon('close')}</button></header><div class="body team-window">
    <p>You can be in one team at a time, and it pays for you. My workspace stays your own.</p>
    <label class="search">${icon('search')}<input placeholder="Search a team"></label>
    <ul class="choices">${TEAMS.map(({ name, managers, people }, i) => `<li class="${i ? '' : 'on'}"><input type="radio" name="team"${i ? '' : ' checked'}><span><b>${name}</b><span class="muted small">${['Brakes, ABS and ESP', 'ACC, lane keeping and cameras', 'Engine, gearbox and battery', 'Recordings of the test benches'][i]}</span></span><span class="muted small right">${managers.join(' and ')}<br>${people} people</span></li>`).join('')}</ul>
    <label>Reason for joining<textarea rows="2">I do the ABS tests on the new test track from February on.</textarea></label>
    <footer><span class="muted small">The managers of Brake systems will review your request.</span><button class="primary">Send request</button></footer></div></div>`, '.dialog'],

  proxy: [760, () => `<div class="dialog"><header><h2>Your proxy</h2><button class="icon-button">${icon('close')}</button></header><div class="body team-window">
    <p>Answers requests while you are absent. You can still decide on requests yourself.</p>
    <label>Who?${select('Bob Example')}</label>
    <div class="dates"><label>From<input value="25 Jan 2027"></label><label>Until<input value="5 Feb 2027"></label></div>
    <div class="ways">${[['Can', 'check', ['Answer who wants to join', 'Give more AI, up to the limit of the team', 'Accept or decline a service']], ['Cannot', 'close', ['Change the name or the cost center', 'Change the token, the limits or roles', 'Answer an own request']]].map(([name, sign, list]) => `<section class="card"><h3>${name}</h3><ul class="last">${list.map((x) => `<li${sign === 'close' ? ' class="without"' : ''}>${icon(sign, 15)}<span>${x}</span></li>`).join('')}</ul></section>`).join('')}</div>
    <footer><span class="muted small">Bob Example gets a notification, and so do the other managers.</span><button class="primary">Save</button></footer></div></div>`, '.dialog'],

  workspaces: [1240, () => `<div class="files">${bar('Ann Example')}<main><div class="files-head"><div class="popup-anchor"><h2><button class="space-button" aria-expanded="true"><span class="name">Brake tests</span>${icon('down')}</button></h2><div class="popup" style="width:470px"><div class="space-menu">
    <ul class="pinned">${row(`${icon('pin', 14)}Examples`, 'For everyone, view only', '9 recordings')}</ul>
    <h3 class="of-team">Brake systems <a>Open team</a></h3><ul>${row('Brake tests', 'Whole team', '412 recordings, 210 GB', true)}${row('Supplier ABS', 'Chosen people, 3', '96 recordings, 88 GB')}${row('Winter 2027', 'Whole team', '230 recordings, 145 GB')}</ul>
    <h3>Shared with me</h3><ul>${row('ACC', 'Driver assistance, view only', '640 recordings, 720 GB')}</ul>
    <h3>Only for me</h3><ul>${row('My workspace', '', '4 recordings, 1.2 GB')}</ul>
    <form><input placeholder="New workspace for the team"><button disabled>Create</button></form>
    <button class="trash-button">${icon('trash')} Recently deleted</button></div></div></div>
    <button>${icon('share')} Whole team</button><button>${icon('columns')} Databases</button><span class="spacer"></span><div class="usage"><span class="muted">Brake systems <b>640 GB</b> of 1 TB</span>${meter(0.64)}</div><button class="primary">${icon('upload')} Upload</button></div></main></div>`, 'menu'],

  limit: [700, () => `<div class="dialog"><header><h2>Your AI limit of January is used up</h2><button class="icon-button">${icon('close')}</button></header><div class="body team-window">
    <p class="why">${icon('warning')}<span>You have used €100.40 of €100. The team Brake systems can still spend ${euro(BRAKES.budget - BRAKES.total - 2.2)} this month.</span></p>
    <label>How much more do you need this month?<span class="inline">${select('€50')}</span></label>
    <label>What for?<textarea rows="2">Comparing the ABS faults of all winter drives</textarea></label>
    <footer><span class="muted small">Ann Example and David Example can answer. Then your question goes on.</span><button>Use my own token</button><button class="primary">Ask for more</button></footer></div></div>`, '.dialog'],

  administration: [1240, () => page('Ann Example', `
    <div class="files-head"><button>${icon('back')} All files</button><h2>Administration</h2>${tabs('Costs')}<span class="spacer"></span><button>${icon('download')} For finance, as CSV</button><button class="primary">${icon('plus')} Charge a service</button></div>
    <section class="card asking"><h3>To do</h3><ul><li><div>${icon('file', 20)}<b>The bills of December 2026 are ready</b><span class="muted small">4 teams, ${euro(1187.35)}. Nobody has objected</span><span class="spacer"></span><button class="primary">Charge December</button><button>Look at them</button></div></li>
      <li><div>${icon('share', 20)}<b>New team: Chassis</b><span class="muted small">Cost center 4830. Created by Kim Example, 22 Jan 2027</span><span class="spacer"></span><button class="primary">Confirm</button><button>Decline</button></div></li></ul></section>
    <div class="tiles">${INCOME.map(([name, v], i) => tile(name, euro(v), null, [`${all('people')} people in 4 teams`, 'Only with the token of Meadas', 'What is more than in the subscriptions', '2, both accepted by the managers'][i])).join('')}</div>
    <section><div class="files-head"><h3>January 2027, so far</h3><span class="muted">${euro(all('total'))} together</span></div>${table(['Team', '>People', '>Subscriptions', '>AI', '>Storage', '>Services', '>Together', 'Most in a month', ''], TEAMS.map((t) => [`<b>${t.name}</b><div class="muted small">Cost center ${t.center}</div>`, t.people, euro(t.seats), t.token === 'meadas' ? euro(t.ai) : `<span class="muted">${t.token === 'team' ? 'Token of the team' : 'Own tokens'}</span>`, euro(t.space), euro(t.service), `<b>${euro(t.total)}</b>`, `${meter(t.total / t.budget)}<span class="muted">${whole(t.budget)}</span>`, '<button>Manage</button>']))}</section>`), '.files'],

  prices: [1240, () => page('Ann Example', `
    <div class="files-head"><button>${icon('back')} All files</button><h2>Administration</h2>${tabs('Prices')}<span class="spacer"></span><span class="muted">In euro. Valid since 1 Jan 2027</span><button class="primary">${icon('edit')} New prices from 1 February</button></div>
    <section>${table(['Field', '>Price', 'How it is counted'], [['<b>Subscription</b>', `${whole(PRICE.seat)} a month`, `For each person in a team, with ${PRICE.gb} GB of storage for the team`], ['<b>More storage</b>', `${euro(PRICE.perGb)} for each GB`, 'The highest day of the month'], ['<b>AI with the token of Meadas</b>', 'By the model, see below', 'Each request, with the price of this moment'], ['<b>Services of the development team</b>', 'An amount for each one', 'Only after a manager of the team has accepted it']])}</section>
    <section><div class="files-head"><h3>AI models</h3><span class="muted">For 1 million tokens, only with the token of Meadas</span><span class="spacer"></span><button>${icon('plus')} Add a model</button></div>${table(['Model', '>Tokens sent', '>Tokens received', '>A question of the assistant, about', ''], [['<b>example-model-large</b>', '€3.00', '€15.00', '€0.74', '<button>Change</button>'], ['<b>example-model-small</b>', '€0.25', '€1.25', '€0.06', '<button>Change</button>'], ['<b>own-server-model</b>', '€0.00', '€0.00', '€0.00', '<button>Change</button>']])}</section>`), '.files'],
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
  .dialog.wide { width: 720px; }
  .two-buttons { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; width: 100%; }
  .dates { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .dates input { width: 100%; }
  .ways ul.last { margin-bottom: 2px; }
  .pair { display: grid; grid-template-columns: 2fr 1fr; gap: 12px; }
  .pair input, .team-window > label > input { width: 100%; }
  .team-window .inline { display: flex; align-items: center; gap: 10px; }
  .ask { display: block; margin-bottom: 6px; font-weight: 500; }
  .choices a { color: var(--on-text); font-weight: 500; }
  .ways { display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px; }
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
  .of-team a { margin-left: auto; font-weight: 500; color: var(--on-text); }
  .usage { display: grid; gap: 4px; }
  .usage .meter { width: 190px; }
  .drawing { width: 1240px; padding: 36px 40px 40px; font-size: 16px; line-height: 1.4; background: var(--chrome); }
  .drawing :is(h1, h2, h3, p, ol, dl, dd) { margin: 0; padding: 0; }
  .drawing h1 { font: 600 28px/1.2 var(--font); letter-spacing: 0; text-transform: none; }
  .drawing h2 { margin: 34px 0 14px; font-size: 19px; }
  .drawing h3 { display: flex; align-items: center; gap: 10px; font-size: 18px; }
  .drawing h3.of { margin-bottom: 10px; color: var(--on-text); }
  .drawing b { font-weight: 600; }
  .drawing .sub { margin-top: 4px; font-size: 17px; color: var(--text-2); }
  .drawing .note { margin-top: 16px; font-size: 15px; text-align: center; }
  .drawing .box { padding: 18px 20px; border: 1px solid var(--line); border-radius: 8px; background: var(--plot); }
  .drawing .box svg { flex: none; color: var(--on-text); }
  .drawing .box.wide, .drawing .box.total { display: flex; align-items: center; gap: 16px; width: 780px; margin: 0 auto; }
  .drawing .sub + .wide { margin-top: 26px; }
  .drawing .box.total { width: 640px; }
  .drawing .box.on, .drawing .box.total { border: 2px solid var(--on); }
  .drawing .chip { display: inline-block; margin: 3px 4px 0 0; padding: 2px 9px; border: 0; border-radius: 5px; font-size: 15px; font-weight: 500; background: var(--raised); color: var(--text); }
  .drawing h3 .chip { margin: 0 0 0 auto; }
  .drawing .on .chip { background: var(--on-soft); color: var(--on-text); }
  .drawing .lines { display: block; }
  .drawing :is(.lines, .up) path { fill: none; stroke: var(--edge); stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
  .drawing .up path { stroke: var(--on-text); stroke-width: 2.4; }
  .drawing .three { display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; }
  .drawing .ways { display: grid; grid-template-columns: 1fr 1fr; padding: 14px 60px; }
  .drawing .ways > div { display: flex; align-items: center; justify-content: center; gap: 14px; }
  .drawing .ways .muted, .drawing .seat .muted, .drawing li .muted { display: block; }
  .drawing .seat { display: flex; align-items: center; gap: 10px; padding: 9px 0; border-top: 1px solid var(--grid); line-height: 1.25; }
  .drawing .seat .muted, .drawing li .muted { font-size: 15px; }
  .drawing .circle { display: grid; place-items: center; flex: none; width: 30px; height: 30px; border: 2px solid var(--on-text); border-radius: 50%; font-size: 13px; font-weight: 600; background: var(--on-text); color: var(--on-on); }
  .drawing .circle.proxy { background: none; color: var(--on-text); }
  .drawing .circle.member { border-color: var(--text-2); background: var(--text-2); }
  .drawing dl { display: grid; grid-template-columns: 96px 1fr; gap: 5px 8px; margin-top: 8px; }
  .drawing .seat + dl { margin-top: 6px; padding-top: 10px; border-top: 1px solid var(--line); }
  .drawing dt { color: var(--text-2); }
  .drawing .sum { display: grid; grid-template-columns: 1fr 16px 1fr 16px 1fr 16px 1fr; gap: 8px; }
  .drawing .sum .box { display: flex; flex-direction: column; }
  .drawing .sum p { flex: 1; margin: 8px 0 14px; }
  .drawing .sum i { align-self: center; font-size: 30px; font-style: normal; text-align: center; color: var(--edge); }
  .drawing .amount { font-size: 24px; }
  .drawing .total .amount { margin-left: auto; font-size: 30px; }
  .drawing ol { display: grid; grid-template-columns: repeat(5, 1fr); list-style: none; }
  .drawing li { position: relative; padding-top: 30px; }
  .drawing li::before { position: absolute; top: 9px; left: 0; right: 0; height: 2px; background: var(--edge); content: ''; }
  .drawing li:last-child::before { display: none; }
  .drawing li::after { position: absolute; top: -3px; left: -4px; box-sizing: content-box; width: 18px; height: 18px; border: 4px solid var(--chrome); border-radius: 50%; background: var(--on-text); content: ''; }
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
