import { createFileRoute } from '@tanstack/react-router'

import { optionalText } from '../routing/search'
import type { RequestsSearch } from '../routing/state'

/** A Requester's own requests (their start page), or everyone's requests for an admin. */
export const Route = createFileRoute('/requests/')({
  validateSearch: (search: Record<string, unknown>): RequestsSearch => ({
    kind: optionalText(search.kind),
    query: optionalText(search.query),
  }),
  staticData: { permission: 'requests.view', requester: true, titleKey: 'page.requests.title' },
})
