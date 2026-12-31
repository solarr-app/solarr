import { useNavigate, useSearch } from '@tanstack/react-router'

import type { DiscoveryFeed, RemainingRequests } from '../../api/reads'
import { usePageViews, useRememberPage } from '../../routing/remembered'
import type { RequestsSearch, RequestsTab } from '../../routing/state'

export type RequestsView = {
  /** The address as it stands, for the way back from a title. */
  asked: RequestsSearch
  feed: DiscoveryFeed
  hideAvailable: boolean
  /** True when every allowed media type is included (no subset filter). */
  isAll: boolean
  /** Resolved allowed media types currently shown, in host order. */
  kinds: readonly string[]
  /** Kinds sent to the host's discover/search APIs (`['all']` when all of 2+ kinds). */
  apiKinds: readonly string[]
  /** Cache identity naming the effective allowed, set-up kinds so revocations never serve stale titles. */
  scopeKey: string
  /** The submitted search, or empty. */
  query: string
  /** Active top-level tab (`discover` or `requests`). */
  tab: RequestsTab
  /** Changes part of the view and keeps the rest of it. */
  show: (
    change: Partial<RequestsSearch>,
    options?: { replace?: boolean; resetScroll?: boolean },
  ) => void
  /** Resets the media-type filter to every allowed kind and saves the preference. */
  selectAllKinds: () => void
  /** Toggles one allowed media type in the filter and saves the preference. */
  toggleKind: (kind: string, selected: boolean) => void
}

/** Keeps only allowed kinds, deduplicated in `allowedKinds` order. */
function allowedSubset(
  requested: readonly string[] | null | undefined,
  allowedKinds: readonly string[],
): readonly string[] | null {
  if (requested === null || requested === undefined || requested.length === 0) return null
  const picked = new Set(requested)
  const valid = allowedKinds.filter((kind) => picked.has(kind))
  if (valid.length === 0 || valid.length === allowedKinds.length) return null
  return valid
}

/**
 * What a Requester is looking at. The address holds it, so that Back, a reload
 * and a copied link show the same; when the address leaves media types out, the
 * account's remembered selection applies (ADR-0068).
 */
export function useRequestsView(allowed: readonly RemainingRequests[]): RequestsView {
  const asked: RequestsSearch = useSearch({ strict: false })
  const navigate = useNavigate()
  const savedKinds = usePageViews().requests.kinds
  const remember = useRememberPage('requests')

  const allowedKinds = allowed.map((entry) => entry.kind)
  const [only] = allowed

  let subset: readonly string[] | null = null
  if (allowed.length > 1) {
    if (asked.kind === 'all') {
      subset = null
    } else if (asked.kind !== undefined) {
      subset = allowedSubset(
        asked.kind.split(',').filter((part) => part.length > 0),
        allowedKinds,
      )
    } else {
      subset = allowedSubset(savedKinds, allowedKinds)
    }
  }

  const isAll = subset === null
  const kinds = allowed.length === 1 && only !== undefined ? [only.kind] : (subset ?? allowedKinds)
  const apiKinds =
    allowed.length === 1 && only !== undefined ? [only.kind] : isAll ? ['all'] : kinds
  const scopeKey = allowed
    .filter((entry) => entry.setUp && kinds.includes(entry.kind))
    .map((entry) => entry.kind)
    .join(',')

  const show: RequestsView['show'] = (change, { replace = true, resetScroll = true } = {}) =>
    void navigate({
      replace,
      resetScroll,
      search: (current) => ({ ...current, ...change }),
      to: '/requests',
    })

  const applyKinds = (next: readonly string[] | null) => {
    const normalized = allowedSubset(next, allowedKinds)
    remember({ kinds: normalized }, ['kinds'])
    show({ kind: normalized === null ? undefined : normalized.join(',') })
  }

  const selectAllKinds = () => {
    applyKinds(null)
  }

  const toggleKind = (kind: string, selected: boolean) => {
    if (!allowedKinds.includes(kind)) return
    if (isAll) {
      applyKinds(selected ? [kind] : allowedKinds.filter((entry) => entry !== kind))
      return
    }
    const next = selected ? [...kinds, kind] : kinds.filter((entry) => entry !== kind)
    applyKinds(next.length === 0 ? null : next)
  }

  return {
    apiKinds,
    asked,
    feed: asked.feed ?? 'trending',
    hideAvailable: asked.hideAvailable === true,
    isAll,
    kinds,
    query: asked.query ?? '',
    scopeKey,
    selectAllKinds,
    show,
    tab: asked.tab ?? 'discover',
    toggleKind,
  }
}
