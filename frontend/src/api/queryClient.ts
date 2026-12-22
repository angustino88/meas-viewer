import { QueryClient } from '@tanstack/react-query'
import { ApiError } from './client'

/** One for the whole app, also for code outside of React such as the uploads. */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      gcTime: 60_000, // chart data is large, so unused viewports leave memory soon
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
})
