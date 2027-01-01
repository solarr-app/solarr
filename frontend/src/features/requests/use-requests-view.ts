import { useNavigate, useSearch } from '@tanstack/react-router'

import type { DiscoveryFeed, RemainingRequests } from '../../api/reads'
import { usePageViews, useRememberPage } from '../../routing/remembered'
import type { DiscoverSearch } from '../../routing/state'
import { usePermission } from '../../shell/permissions'

export type RequestsView = {
  /** The address as it stands, for the way back from a title. */
  asked: DiscoverSearch
  feed: DiscoveryFeed
  hideAvailable: boolean
  /** Single active allowed media type currently shown on Discover. */
  kind: string
  /** Single-element list sent to the host's discover/search APIs. */
  apiKinds: readonly string[]
  /** Cache identity naming the active kind when set up so revocations never serve stale titles. */
  scopeKey: string
  /** The submitted search, or empty. */
  query: string
  /** Changes part of the view and keeps the rest of it. */
  show: (
    change: Partial<DiscoverSearch>,
    options?: { replace?: boolean; resetScroll?: boolean },
  ) => void
  /** Switches to one allowed media type and saves the preference. */
  selectKind: (kind: string) => void
}

/**
 * Resolves the single active media type from the URL, saved preference, and
 * allowed list. Legacy `?kind=all`, comma-separated URLs, and multi-kind
 * saved preferences fall back cleanly to the first valid allowed kind.
 */
export function resolveActiveKind(
  askedKind: string | undefined,
  savedKinds: readonly string[] | null | undefined,
  allowed: readonly RemainingRequests[],
): string {
  if (allowed.length === 0) return ''
  const allowedKinds = allowed.map((entry) => entry.kind)

  if (askedKind !== undefined && askedKind !== 'all') {
    const match = askedKind
      .split(',')
      .filter((part) => part.length > 0)
      .find((part) => allowedKinds.includes(part))
    if (match !== undefined) return match
  }

  if (savedKinds !== null && savedKinds !== undefined) {
    const match = savedKinds.find((entry) => allowedKinds.includes(entry))
    if (match !== undefined) return match
  }

  return (allowed.find((entry) => entry.setUp) ?? allowed[0])?.kind ?? ''
}

/**
 * What a Requester is looking at. The address holds it, so that Back, a reload
 * and a copied link show the same; when the address leaves the media type out,
 * the account's remembered selection applies (ADR-0068).
 */
export function useRequestsView(allowed: readonly RemainingRequests[]): RequestsView {
  const asked: DiscoverSearch = useSearch({ strict: false })
  const navigate = useNavigate()
  const savedKinds = usePageViews().requests.kinds
  const remember = useRememberPage('requests')
  const isBrowseOperator = usePermission('discover.browse')

  const allowedKinds = allowed.map((entry) => entry.kind)
  const kind = resolveActiveKind(asked.kind, savedKinds, allowed)
  const activeEntry = allowed.find((entry) => entry.kind === kind)
  const apiKinds: readonly string[] = kind.length > 0 ? [kind] : []
  const scopeKey = isBrowseOperator || activeEntry?.setUp === true ? kind : ''

  const show: RequestsView['show'] = (change, { replace = true, resetScroll = true } = {}) =>
    void navigate({
      replace,
      resetScroll,
      search: (current) => ({ ...current, ...change }),
      to: '/discover',
    })

  const selectKind = (next: string) => {
    if (!allowedKinds.includes(next)) return
    remember({ kinds: [next] }, ['kinds'])
    show({ kind: next })
  }

  return {
    apiKinds,
    asked,
    feed: asked.feed ?? 'trending',
    hideAvailable: asked.hideAvailable === true,
    kind,
    query: asked.query ?? '',
    scopeKey,
    selectKind,
    show,
  }
}
