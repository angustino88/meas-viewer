import { create } from 'zustand'
import type { NewFeedback } from '../../api/types'

type Draft = Pick<NewFeedback, 'kind' | 'title' | 'text'> & { pictures: File[] }
const EMPTY: Draft = { kind: 'bug', title: '', text: '', pictures: [] }

/** The form is over every page, and what was written stays when it is closed to look something up. */
export const useFeedback = create<{ open: boolean; draft: Draft }>()(() => ({ open: false, draft: EMPTY }))
export const openFeedback = () => useFeedback.setState({ open: true })
export const closeFeedback = () => useFeedback.setState({ open: false })
export const write = (change: Partial<Draft>) => useFeedback.setState(({ draft }) => ({ draft: { ...draft, ...change } }))
export const forgetDraft = () => useFeedback.setState({ draft: EMPTY })
export const forgetFeedback = () => useFeedback.setState({ open: false, draft: EMPTY })

export const reportCrash = (error: Error) => useFeedback.setState({
  open: true,
  draft: { ...EMPTY, title: `This page could not be shown: ${error.message}`.slice(0, 120), text: `What I have done before:\n\n\nTechnical details:\n${(error.stack ?? error.message).slice(0, 4000)}` },
})
