import { createFileRoute } from '@tanstack/react-router'

import { providerInstancesQuery } from '../api/queries'
import { rssSyncQuery } from '../api/rss-sync'
import { searchSweepQuery } from '../api/search-sweep'

// One Settings section per plugin kind, all rendering the providers page.
export const Route = createFileRoute('/settings/indexers')({
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(providerInstancesQuery('indexer'))
    void context.queryClient.prefetchQuery(searchSweepQuery())
    void context.queryClient.prefetchQuery(rssSyncQuery())
  },
  staticData: { titleKey: 'providers.kind.indexer' },
})
