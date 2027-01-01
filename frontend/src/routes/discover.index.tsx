import { createFileRoute } from '@tanstack/react-router'

import { memberOf, optionalFlag, optionalText } from '../routing/search'
import { discoveryFeeds, type DiscoverSearch } from '../routing/state'

/** Discover: browse and search titles allowed for this account. */
export const Route = createFileRoute('/discover/')({
  validateSearch: (search: Record<string, unknown>): DiscoverSearch => ({
    feed: memberOf(discoveryFeeds, search.feed),
    hideAvailable: optionalFlag(search.hideAvailable),
    kind: optionalText(search.kind),
    query: optionalText(search.query),
  }),
  staticData: {
    permission: 'discover.browse',
    requester: true,
    titleKey: 'requests.discover.title',
  },
})
