import { hint } from '../workspace/shortcuts'
import { Icon } from '../../shared/ui'
import { newsText } from './feedback'
import { useNews } from './queries'
import { openFeedback } from './state'

/** On every page. The number says that there is something to read. `compact` has no text, for a recording, where there is little space. */
export function FeedbackButton({ compact = false }: { compact?: boolean }) {
  const news = useNews().data
  const what = news ? newsText(news) : ''
  const label = compact ? hint('feedback') : 'Report a problem, ask for something, or get help'
  return (
    <button type="button" className={`feedback-button ${compact ? 'icon-button' : ''}`} aria-label={`Feedback${what && `, ${what}`}`} title={what ? `${label}\n${what}` : label} onClick={openFeedback}>
      <Icon name="feedback" />{!compact && ' Feedback'}
      {what && <span className="news-count" aria-hidden="true">{news!.answers + (news!.board ?? 0)}</span>}
    </button>
  )
}
