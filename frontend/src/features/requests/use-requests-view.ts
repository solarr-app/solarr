import { useNavigate, useSearch } from '@tanstack/react-router'

import type { DiscoveryFeed, RemainingRequests } from '../../api/reads'
import type { RequestsSearch, RequestsTab } from '../../routing/state'

export type RequestsView = {
  /** The address as it stands, for the way back from a title. */
  asked: RequestsSearch
  feed: DiscoveryFeed
  hideAvailable: boolean
  /** One allowed media type, or `all`. */
  kind: string
  /** The submitted search, or empty. */
  query: string
  /** Active top-level tab (`discover` or `requests`). */
  tab: RequestsTab
  /** Changes part of the view and keeps the rest of it. */
  show: (
    change: Partial<RequestsSearch>,
    options?: { replace?: boolean; resetScroll?: boolean },
  ) => void
}

/**
 * What a Requester is looking at. The address holds it, so that Back, a reload
 * and a copied link show the same; what is the default is left out of it.
 */
export function useRequestsView(allowed: readonly RemainingRequests[]): RequestsView {
  const asked: RequestsSearch = useSearch({ strict: false })
  const navigate = useNavigate()
  const [only] = allowed
  // An unknown media type, or one this account may not request, is no choice.
  const isAllowed = allowed.some((entry) => entry.kind === asked.kind)
  return {
    asked,
    feed: asked.feed ?? 'trending',
    hideAvailable: asked.hideAvailable === true,
    kind:
      allowed.length === 1 && only !== undefined
        ? only.kind
        : isAllowed && asked.kind !== undefined
          ? asked.kind
          : 'all',
    query: asked.query ?? '',
    tab: asked.tab ?? 'discover',
    show: (change, { replace = true, resetScroll = true } = {}) =>
      void navigate({
        replace,
        resetScroll,
        search: (current) => ({ ...current, ...change }),
        to: '/requests',
      }),
  }
}
