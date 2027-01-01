import { createFileRoute, notFound, redirect, rootRouteId } from '@tanstack/react-router'

import { sessionKey, type Session } from '../api/queries'
import { canOpenRequestsList, isLegacyDiscoverRedirect } from '../routing/requester-access'
import { memberOf, optionalFlag, optionalText } from '../routing/search'
import {
  discoveryFeeds,
  requestStatusFilters,
  requestsTabs,
  type RequestsListSearch,
  type RequestsRouteSearch,
} from '../routing/state'

/** A Requester's or Editor's own requests, or everyone's requests for an admin. */
export const Route = createFileRoute('/requests/')({
  validateSearch: (search: Record<string, unknown>): RequestsRouteSearch => ({
    feed: memberOf(discoveryFeeds, search.feed),
    hideAvailable: optionalFlag(search.hideAvailable),
    kind: optionalText(search.kind),
    media: optionalText(search.media),
    q: optionalText(search.q),
    query: optionalText(search.query),
    status: memberOf(requestStatusFilters, search.status),
    tab: memberOf(requestsTabs, search.tab),
  }),
  beforeLoad: ({ context, search }) => {
    const hasLegacyDiscover =
      search.tab === 'discover' ||
      search.kind !== undefined ||
      search.query !== undefined ||
      search.feed !== undefined ||
      search.hideAvailable !== undefined

    // Redirect legacy Discover links before list-role closure so Viewers follow them to /discover.
    if (isLegacyDiscoverRedirect(search)) {
      throw redirect({
        replace: true,
        search: {
          ...(search.feed === undefined ? {} : { feed: search.feed }),
          ...(search.hideAvailable === undefined ? {} : { hideAvailable: search.hideAvailable }),
          ...(search.kind === undefined ? {} : { kind: search.kind }),
          ...(search.query === undefined ? {} : { query: search.query }),
        },
        to: '/discover',
      })
    }

    const session = context.queryClient.getQueryData<Session>(sessionKey)
    if (session !== undefined && !canOpenRequestsList(session)) {
      throw notFound({ routeId: rootRouteId })
    }

    if (search.tab !== undefined || hasLegacyDiscover) {
      const listSearch: RequestsListSearch = {
        ...(search.media === undefined ? {} : { media: search.media }),
        ...(search.q === undefined ? {} : { q: search.q }),
        ...(search.status === undefined || search.status === 'all'
          ? {}
          : { status: search.status }),
      }
      throw redirect({
        replace: true,
        search: listSearch,
        to: '/requests',
      })
    }
  },
  staticData: { permission: 'discover.browse', requester: true, titleKey: 'page.requests.title' },
})
