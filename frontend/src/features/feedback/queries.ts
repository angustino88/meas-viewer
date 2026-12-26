import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { Board, FeedbackChange } from '../../api/types'

const BOARD = ['feedback', 'board']

// All keys begin with "feedback", because a change of one request is also in the lists and the numbers.
export const useNews = () => useQuery({ queryKey: ['feedback', 'news'], queryFn: api.feedbackNews, refetchInterval: 60_000, staleTime: 30_000 })
export const useOwn = () => useQuery({ queryKey: ['feedback', 'own'], queryFn: api.ownFeedback, refetchInterval: 30_000, staleTime: 0 })
export const useBoard = (enabled: boolean) => useQuery({ queryKey: BOARD, queryFn: api.feedbackBoard, refetchInterval: 30_000, staleTime: 0, enabled })
export const useRequest = (number: number) => useQuery({ queryKey: ['feedback', 'one', number], queryFn: () => api.feedback(number), refetchInterval: 30_000, staleTime: 0 })

/** Does something with requests, and reads everything again. */
export function useAct() {
  const client = useQueryClient()
  return useMutation({ mutationFn: (f: () => Promise<unknown>) => f(), onSettled: () => Promise.all(['feedback', 'notifications'].map((key) => client.invalidateQueries({ queryKey: [key] }))) })
}

/** Changes a request on the board. A card moves at once, and goes back when the server refuses it. */
export function useChange() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, change }: { id: string; change: FeedbackChange }) => api.changeFeedback(id, change),
    onMutate: async ({ id, change }) => {
      await client.cancelQueries({ queryKey: BOARD })
      client.setQueryData<Board>(BOARD, (old) => old && { ...old, rows: old.rows.map((x) => (x.id === id ? { ...x, ...change } : x)) })
    },
    onSettled: () => client.invalidateQueries({ queryKey: ['feedback'] }),
  })
}
