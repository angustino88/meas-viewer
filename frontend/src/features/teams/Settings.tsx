import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { AiWay, Team, TeamAi } from '../../api/types'
import { amountText, readAmount } from '../../shared/money'
import { Dialog, Notice } from '../../shared/ui'
import { TOKENS } from '../account/tokens'
import { useRefreshTeams } from './state'
import { changeText, date } from './teams'
import { TeamFields } from './TeamWindow'

const PAGES = { general: 'General', ai: 'AI token', limits: 'Limits', history: 'Change history' } as const
type Page = keyof typeof PAGES

export function TeamSettings({ team, open, onClose }: { team: Team; open: boolean; onClose: () => void }) {
  const [page, setPage] = useState<Page>('general')
  const pages = (Object.keys(PAGES) as Page[]).filter((x) => (x !== 'ai' || team.ai) && (x !== 'history' || team.changes.length))
  const at = pages.includes(page) ? page : 'general'
  return (
    <Dialog title="Team settings" open={open} onClose={onClose} className="team-dialog">
      <div className="team-window">
        <div className="segmented" role="group" aria-label="Settings">{pages.map((x) => <button key={x} type="button" aria-pressed={at === x} onClick={() => setPage(x)}>{PAGES[x]}</button>)}</div>
        {at === 'general' ? <General team={team} done={onClose} /> : at === 'ai' ? <Token team={team} ai={team.ai!} done={onClose} /> : at === 'limits' ? <Limits team={team} done={onClose} /> : <History team={team} />}
      </div>
    </Dialog>
  )
}

/** Changes the team, and closes the window when it has worked. */
function useSave(change: () => Promise<void>, done: () => void) {
  const refresh = useRefreshTeams()
  return useMutation({ mutationFn: change, onSuccess: async () => { await refresh(); done() } })
}

function General({ team, done }: { team: Team; done: () => void }) {
  const [name, setName] = useState(team.name), [center, setCenter] = useState(team.cost_center ?? ''), [about, setAbout] = useState(team.about)
  const save = useSave(() => api.changeTeam(team.id, { name, about, cost_center: center }), done)
  const close = useSave(() => api.closeTeam(team.id), () => { done(); location.hash = '#/' })
  const ready = !!name.trim() && !!center.trim() && (name !== team.name || center !== team.cost_center || about !== team.about)
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && !save.isPending) save.mutate() }
  const error = save.error ?? close.error
  return (
    <>
      <form onSubmit={submit}>
        <TeamFields {...{ name, setName, center, setCenter, about, setAbout }} />
        {error && <Notice tone="error">{error.message}</Notice>}
        <footer><span className="muted small">Changes take effect immediately, also on bills that have not been charged. Administrators are notified when the cost center changes.</span><button type="submit" className="primary" disabled={!ready || save.isPending}>Save</button></footer>
      </form>
      <section>
        <h3>Close team</h3>
        <footer><span className="muted small">All memberships end. The team must not have any workspaces.</span><button type="button" className="danger" disabled={close.isPending} onClick={() => { if (confirm(`Close ${team.name}? All memberships end, and the team cannot be restored.`)) close.mutate() }}>Close team</button></footer>
      </section>
    </>
  )
}

function Token({ team, ai, done }: { team: Team; ai: TeamAi; done: () => void }) {
  const [way, setWay] = useState<AiWay>(ai.used)
  const [provider, setProvider] = useState(ai.provider || (ai.choices[0]?.name ?? ''))
  const [token, setToken] = useState('')
  const [model, setModel] = useState(ai.model)
  const save = useSave(() => api.setTeamAi(team.id, way === 'team' ? { way, provider, token: token.trim(), model: model.trim() } : { way }), done)
  const needed = !ai.ending || ai.provider !== provider // a token never goes to another AI
  const at = ai.choices.find((x) => x.name === provider)
  const choices: [AiWay, boolean, string][] = [
    ['own', ai.own, ai.own ? 'Each member enters a token of their own. Meadas does not bill the AI' : 'Not available: the AI of this server does not use HTTPS'],
    ['team', ai.can_keep && ai.choices.length > 0, !ai.choices.length ? 'Not available: the AI of this server does not use HTTPS' : ai.can_keep ? 'One token for all members, which you enter here. Meadas does not bill the AI' : 'Not available: an administrator must set TOKEN_KEY on the server first'],
    ['server', !!ai.server, !ai.server ? 'Not available: this server has no token for the AI' : team.costs ? 'Provided by Meadas, and billed to your team each month' : 'Provided by Meadas'],
  ]
  const submit = (e: FormEvent) => { e.preventDefault(); if (!save.isPending) save.mutate() }
  return (
    <form className="ai-token" onSubmit={submit}>
      <p>Select the token that the members of this team use for the AI. Members can always use a personal token instead.</p>
      {ai.refused_at && <Notice tone="warning">The AI provider has refused the team token since {date(ai.refused_at)}. Enter a new token.</Notice>}
      <div className="choices" role="radiogroup" aria-label="Token of the team">
        {choices.map(([x, possible, about]) => (
          <div key={x} className="choice">
            <label>
              <input type="radio" name="team-ai" checked={way === x} disabled={!possible} onChange={() => { setWay(x); save.reset() }} />
              <span className="about"><b>{x === 'own' ? 'Personal tokens' : TOKENS[x]}</b><span className="muted">{about}</span></span>
            </label>
            {x === 'team' && way === x && (
              <div className="more">
                {ai.choices.length > 1 ? <label>AI<select value={provider} onChange={(e) => { setProvider(e.target.value); setModel(e.target.value === ai.provider ? ai.model : '') }}>{ai.choices.map((y) => <option key={y.name} value={y.name}>{y.name}</option>)}</select></label> : <span className="model"><span>AI</span><b>{provider}</b></span>}
                <label>Token<input type="password" autoComplete="new-password" spellCheck={false} required={needed} value={token} placeholder={needed ? `The key issued by ${provider}` : `Current token: …${ai.ending}. Leave empty to keep it`} onChange={(e) => setToken(e.target.value)} /></label>
                <label>Model<input autoComplete="off" spellCheck={false} maxLength={180} value={model} placeholder={`Default: ${at?.model}`} onChange={(e) => setModel(e.target.value)} /></label>
                <span className="muted small">The token is tested before it is saved, and stored encrypted. Only its last characters are shown afterwards, and nobody can read it in Meadas.</span>
              </div>
            )}
            {x === 'server' && way === x && ai.server && <div className="more"><span className="model"><span>Model</span><b>{ai.server.model}</b></span></div>}
          </div>
        ))}
      </div>
      {save.error && <Notice tone="error">{save.error.message}</Notice>}
      <footer><span /><button type="submit" className="primary" disabled={save.isPending || (way === 'team' ? needed && !token.trim() : way === ai.way)}>{save.isPending && way === 'team' ? 'Testing the token…' : 'Save'}</button></footer>
    </form>
  )
}

function Limits({ team, done }: { team: Team; done: () => void }) {
  const [most, setMost] = useState(amountText(team.most)), [person, setPerson] = useState(amountText(team.most_ai))
  const [all, each] = [readAmount(most), readAmount(person)]
  const save = useSave(() => api.setTeamLimits(team.id, all ?? null, each ?? null), done)
  const ready = all !== undefined && each !== undefined && (all !== team.most || each !== team.most_ai)
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && !save.isPending) save.mutate() }
  return (
    <form onSubmit={submit}>
      {!team.costs && <p className="why">Meadas does not bill anything at present. Limits take effect once prices are set.</p>}
      <div className="pair even">
        <label>Monthly limit of the team, in {team.currency}<input type="number" min={0} step="0.01" placeholder="No limit" value={most} onChange={(e) => setMost(e.target.value)} /></label>
        <label>AI limit per person and month, in {team.currency}<input type="number" min={0} step="0.01" placeholder="No limit" value={person} onChange={(e) => setPerson(e.target.value)} /></label>
      </div>
      <ul className="muted small plain">
        <li>Managers are notified when the team reaches 80% and 100% of its limit.</li>
        <li>At the limit, the Meadas token, uploads that require additional storage, new members and services are blocked until the next month. Existing data is not affected.</li>
        <li>Members who reach their AI limit can request more for the month.</li>
      </ul>
      {save.error && <Notice tone="error">{save.error.message}</Notice>}
      <footer><span /><button type="submit" className="primary" disabled={!ready || save.isPending}>Save</button></footer>
    </form>
  )
}

const History = ({ team }: { team: Team }) => (
  <table className="report-table">
    <thead><tr><th>Setting</th><th>Previous value</th><th>New value</th><th>Changed by</th><th className="right">Date</th></tr></thead>
    <tbody>{team.changes.map((x) => { const [what, before, after] = changeText(x, team.currency); return <tr key={`${x.at} ${x.what}`}><td>{what}</td><td>{before}</td><td>{after}</td><td>{x.by}</td><td className="right">{date(x.at)}</td></tr> })}</tbody>
  </table>
)
