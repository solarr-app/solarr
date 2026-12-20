import { createFileRoute } from '@tanstack/react-router'

import { metadataSearchQuery } from '../api/queries'
import { optionalText } from '../routing/search'
import type { AddSearch } from '../routing/state'

export const Route = createFileRoute('/add')({
  validateSearch: (search: Record<string, unknown>): AddSearch => ({
    kind: optionalText(search.kind),
    query: optionalText(search.query),
  }),
  loaderDeps: ({ search }) => search,
  // Only a real question is prefetched. An empty term is not a search, and
  // asking the host to search for nothing would be a 422 nobody requested.
  loader: ({ context, deps }) => {
    if (deps.query !== undefined) {
      void context.queryClient.prefetchQuery(
        metadataSearchQuery({ kind: deps.kind, query: deps.query }),
      )
    }
  },
  staticData: { titleKey: 'page.add.title' },
})
