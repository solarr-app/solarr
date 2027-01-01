import { createLazyFileRoute } from '@tanstack/react-router'

import { ProvidersPage } from '../features/providers-page'
import { SearchSweepPage } from '../features/search-sweep-page'

export const Route = createLazyFileRoute('/settings/indexers')({
  component: IndexersRoute,
})

// When indexers are read and searched sits under them, as Sonarr's Indexers
// › Options holds RSS sync.
function IndexersRoute() {
  return (
    <div className="grid min-w-0 gap-6">
      <ProvidersPage kind="indexer" />
      <SearchSweepPage />
    </div>
  )
}
