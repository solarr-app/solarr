import { createLazyFileRoute, useNavigate } from '@tanstack/react-router'

import { BlocklistPage } from '../features/blocklist-page'
import type { BlocklistSearch } from '../routing/state'

export const Route = createLazyFileRoute('/_activity/blocklist')({
  component: BlocklistRoute,
})

function BlocklistRoute() {
  const search = Route.useSearch()
  // LazyRoute does not expose fullPath, so the literal path is used instead.
  const navigate = useNavigate({ from: '/blocklist' })
  return (
    <BlocklistPage
      onSearch={(next) => {
        void navigate({
          search: (previous: BlocklistSearch) => ({ ...previous, ...next, page: next.page ?? 1 }),
        })
      }}
      search={search}
    />
  )
}
