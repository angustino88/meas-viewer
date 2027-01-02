import type { PeopleDay, Report } from '../../api/types'
import { formatCount } from '../../shared/format'
import { DayChart } from './charts'
import { busiest, calendar, formatDay } from './report'
import { date } from './save'

const time = (text: string) => new Date(text).toLocaleTimeString('en-GB', { timeStyle: 'short' })

/** How many people work at the same time, which says when the server needs to grow. */
export function Together({ report: { together, days } }: { report: Report }) {
  const { since, history } = together
  const most = busiest(together)
  return (
    <section className="card">
      <h3>People at the same time</h3>
      <p className="muted small">
        The highest number of people using Meadas within the same 10 minutes of each day.
        {most && ` The highest number is ${formatCount(most.people)}, on ${date(most.at!)} at ${time(most.at!)}.`}
        {since && ` Counted since ${formatDay(since)}.`}
      </p>
      <DayChart points={calendar<PeopleDay>({ days, since, history })} kind="columns" label="Most people at the same time per day" value={(p) => p.row?.people ?? (since && p.day >= since ? 0 : null)}
        about={(p) => (p.row?.at ? `in the 10 minutes from ${time(p.row.at)}` : since && p.day < since ? 'Counting began later' : 'No users')} />
    </section>
  )
}
