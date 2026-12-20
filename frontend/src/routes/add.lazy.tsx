import { createLazyFileRoute, useNavigate } from '@tanstack/react-router'

import { AddPage } from '../features/add-page'
import type { AddSearch } from '../routing/state'

export const Route = createLazyFileRoute('/add')({
  component: AddRoute,
})

function AddRoute() {
  const search = Route.useSearch()
  // LazyRoute does not expose fullPath (createLazyFileRoute's Route type
  // omits it), so the literal path is used instead.
  const navigate = useNavigate({ from: '/add' })
  return (
    <AddPage
      onSearch={(next) => {
        void navigate({ search: (previous: AddSearch) => ({ ...previous, ...next }) })
      }}
      search={search}
    />
  )
}
