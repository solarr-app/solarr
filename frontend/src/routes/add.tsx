import { createFileRoute, redirect } from '@tanstack/react-router'

import { optionalText } from '../routing/search'
import type { AddSearch } from '../routing/state'

/** Legacy `/add` route; redirects operators and viewers to `/discover`. */
export const Route = createFileRoute('/add')({
  validateSearch: (search: Record<string, unknown>): AddSearch => ({
    kind: optionalText(search.kind),
    query: optionalText(search.query),
  }),
  beforeLoad: ({ search }) => {
    throw redirect({
      replace: true,
      search: {
        ...(search.kind === undefined ? {} : { kind: search.kind }),
        ...(search.query === undefined ? {} : { query: search.query }),
      },
      to: '/discover',
    })
  },
  // No `requester: true`: `closeToRequesters` runs before `beforeLoad`, so
  // Requesters continue receiving 404 while Admin/Editor/Viewer redirect.
  staticData: { permission: 'discover.browse' },
})
