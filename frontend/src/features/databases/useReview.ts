import { queryOptions, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo } from 'react'
import { api } from '../../api/client'
import type { ComparisonReview, PairsByHand, ReviewComment, ReviewedFiles, ReviewMark } from '../../api/types'
import { useMe } from '../login/Login'
import type { BusChoice } from '../trace/databases'
import type { NodeFilter } from './nodes'
import { nodeKey } from './review'

const reviewQuery = (files: ReviewedFiles) => queryOptions({
  queryKey: ['database-review', ...Object.values(files)], queryFn: () => api.comparisonReview(files), refetchInterval: 15_000, staleTime: 0,
})

export interface Review {
  ready: boolean
  error: Error | null
  markOf: (key: string) => ReviewMark | undefined
  commentsOf: (key: string) => ReviewComment[]
  commented: boolean // something has a comment
  mark: (key: string, reviewed: boolean) => void
  comment: (key: string, text: string) => Promise<unknown>
  remove: (id: string) => void
}

const NONE: ReviewComment[] = []

/** `pairs` are kept with the comparison, so that whoever opens it from the list sees the same. */
export function useReview(first: BusChoice, second: BusChoice, node: NodeFilter | null, pairs: PairsByHand): Review {
  const client = useQueryClient()
  const me = useMe().data?.user?.name ?? ''
  const files: ReviewedFiles = { before: first.id, after: second.id, before_cluster: first.cluster, after_cluster: second.cluster, node: nodeKey(node) }
  const query = reviewQuery(files), { queryKey } = query
  const { data, error } = useQuery(query)
  const marking = [...queryKey, 'mark']
  const mark = useMutation({
    mutationKey: marking, scope: { id: 'database-review' }, // one after the other, as they were clicked
    mutationFn: ({ key, reviewed }: { key: string; reviewed: boolean }) => api.markReviewed({ ...files, ...pairs, key, reviewed }),
    // An answer does not know of ticks that are still on their way.
    onSettled: () => { if (client.isMutating({ mutationKey: marking }) === 1) void client.invalidateQueries({ queryKey }) },
  })
  /** The tick does not wait for the server. */
  const tick = (key: string, reviewed: boolean) => {
    void client.cancelQueries({ queryKey })
    client.setQueryData<ComparisonReview>(queryKey, (old) => old && { ...old, marks: [...old.marks.filter((x) => x.key !== key), ...(reviewed ? [{ key, by: me, at: new Date().toISOString() }] : [])] })
    mark.mutate({ key, reviewed })
  }
  const comment = useMutation({ mutationFn: ({ key, text }: { key: string; text: string }) => api.addReviewComment({ ...files, ...pairs, key, text }), onSuccess: (now) => client.setQueryData(queryKey, now) })
  const remove = useMutation({ mutationFn: (id: string) => api.removeReviewComment(id), onSettled: () => client.invalidateQueries({ queryKey }) })
  const { marks, comments } = useMemo(() => {
    const comments = new Map<string, ReviewComment[]>()
    for (const x of data?.comments ?? NONE) comments.set(x.key, [...(comments.get(x.key) ?? NONE), x])
    return { marks: new Map(data?.marks.map((x) => [x.key, x])), comments }
  }, [data])
  return {
    ready: !!data, error: mark.error ?? remove.error ?? error,
    markOf: (key) => marks.get(key), commentsOf: (key) => comments.get(key) ?? NONE, commented: comments.size > 0,
    mark: tick, comment: (key, text) => comment.mutateAsync({ key, text }), remove: (id) => remove.mutate(id),
  }
}
