import type { CostLine, Team, TeamCosts } from '../../api/types'
import { formatMoney, monthName } from '../../shared/money'
import { Meter } from '../../shared/ui'
import { DayChart } from '../admin/charts'
import { PriceLink } from './PriceList'
import { daysOfMonth, PARTS } from './teams'

/** The lines of a bill or of this month, and their sum */
export function CostLines({ lines, total, currency }: { lines: CostLine[]; total: number; currency: string }) {
  return (
    <dl className="cost-lines">
      {lines.map((x, i) => <div key={i}><dt><b>{x.part === 'service' && x.amount < 0 ? 'Credit' : PARTS[x.part]}</b><span className="muted small">{x.text}</span></dt><dd>{formatMoney(x.amount, currency)}</dd></div>)}
      <div className="total"><dt>Total</dt><dd>{formatMoney(total, currency)}</dd></div>
    </dl>
  )
}

const AI_TEXT = {
  own: 'The members of this team use personal tokens, which Meadas does not bill.',
  team: 'This team uses its own token, which Meadas does not bill.',
  server: 'There are no AI costs this month.',
}

/** What this month has cost until now, for managers */
export function MonthCosts({ team, costs }: { team: Team; costs: TeamCosts }) {
  const { currency } = team
  return (
    <div className="cards">
      <section className="card">
        <div className="files-head"><h3>Costs for {monthName(costs.month)}</h3><span className="spacer" /><PriceLink /></div>
        <p className="muted small">Month to date. The bill is issued on the first day of the next month, to cost center {team.cost_center}.</p>
        <CostLines lines={costs.lines} total={costs.total} currency={currency} />
      </section>
      <section className="card">
        <h3>AI costs per day</h3>
        <p className="muted small">Only questions with the Meadas token are billed.</p>
        {costs.ai_days.length ? (
          <DayChart points={daysOfMonth(costs.month, costs.ai_days)} kind="columns" currency={currency} label="AI costs per day" value={(p) => p.row?.cost ?? 0} about={() => 'for the AI'} />
        ) : <p className="empty">{AI_TEXT[team.ai?.used ?? 'server']}</p>}
      </section>
    </div>
  )
}

/** In the list of the people: what one of them has spent */
export function AiCost({ of, currency }: { of: { used: number; limit: number | null } | undefined; currency: string }) {
  if (!of) return null
  return <>{of.limit !== null && <><Meter part={of.limit ? of.used / of.limit : 1} /> </>}{formatMoney(of.used, currency)}{of.limit !== null && <span className="muted"> of {formatMoney(of.limit, currency)}</span>}</>
}
