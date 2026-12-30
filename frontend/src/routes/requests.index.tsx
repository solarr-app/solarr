import { createFileRoute } from '@tanstack/react-router'

import { memberOf, optionalFlag, optionalText } from '../routing/search'
import { discoveryFeeds, requestsTabs, type RequestsSearch } from '../routing/state'

/** A Requester's own requests (their start page), or everyone's requests for an admin. */
export const Route = createFileRoute('/requests/')({
  validateSearch: (search: Record<string, unknown>): RequestsSearch => ({
    feed: memberOf(discoveryFeeds, search.feed),
    hideAvailable: optionalFlag(search.hideAvailable),
    kind: optionalText(search.kind),
    query: optionalText(search.query),
    tab: memberOf(requestsTabs, search.tab),
  }),
  staticData: { permission: 'requests.view', requester: true, titleKey: 'page.requests.title' },
})
