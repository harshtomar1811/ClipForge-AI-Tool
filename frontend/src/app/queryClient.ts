import { QueryClient } from '@tanstack/react-query'

/** Holds everything loaded from the API, shared by all pages. */
export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // The app and the API run on the same computer. "Online" means nothing here.
        networkMode: 'always',
        retry: 1,
        staleTime: 1_000,
      },
      mutations: { networkMode: 'always' },
    },
  })
}
