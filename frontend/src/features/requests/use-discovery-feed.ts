import { useQueries, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { discoverRequestableQuery } from '../../api/queries'
import type { DiscoveryFeed, RequestCandidate } from '../../api/reads'

/** The host serves no page past this one. */
const LAST_PAGE = 50

export type DiscoveryFeedData = {
  /** Every title of the pages read so far, each once; undefined until the first page is in. */
  items: readonly RequestCandidate[] | undefined
  /** Why the first page did not load. */
  error: Error | null
  /** Why the page asked for last did not load. */
  moreError: Error | null
  hasMore: boolean
  isLoadingMore: boolean
  isRetrying: boolean
  /** Media types with nothing to browse, only to search. */
  unsupportedKinds: readonly string[]
  /** Media types whose source did not answer. */
  unavailableKinds: readonly string[]
  loadMore: () => void
  /** Asks again for the pages that failed, or that a media type is missing from. */
  retry: () => void
}

export function candidateKey(
  candidate: Pick<RequestCandidate, 'kind' | 'namespace' | 'value'>,
): string {
  return `${candidate.kind}:${candidate.namespace}:${candidate.value}`
}

/**
 * One discovery feed, page after page. It starts with the pages already read,
 * so that Back from a title finds the list as long as it was left.
 */
export function useDiscoveryFeed(
  kinds: readonly string[],
  feed: DiscoveryFeed,
  scope?: string,
): DiscoveryFeedData {
  const queryClient = useQueryClient()
  const [pages, setPages] = useState(() => pagesRead(queryClient, kinds, feed, scope))
  const results = useQueries({
    queries: Array.from({ length: pages }, (_, index) =>
      discoverRequestableQuery(kinds, feed, index + 1, scope),
    ),
  })
  const [first] = results
  const last = results.at(-1)
  const loaded = results.flatMap(({ data }) => (data === undefined ? [] : [data]))

  // A title can move to a later page between two reads.
  const titles = new Map<string, RequestCandidate>()
  for (const candidate of loaded.flatMap((page) => page.items)) {
    const key = candidateKey(candidate)
    if (!titles.has(key)) titles.set(key, candidate)
  }

  return {
    error: first?.error ?? null,
    hasMore: pages < LAST_PAGE && (last?.data ?? loaded.at(-1))?.hasMore === true,
    isLoadingMore: pages > 1 && last?.isPending === true,
    isRetrying: results.some((page) => page.isFetching),
    items: first?.data === undefined ? undefined : [...titles.values()],
    loadMore: () => setPages((count) => Math.min(count + 1, LAST_PAGE)),
    moreError: last?.data === undefined && pages > 1 ? (last?.error ?? null) : null,
    retry: () => {
      for (const page of results) {
        if (page.error !== null || (page.data?.unavailableKinds.length ?? 0) > 0) {
          void page.refetch()
        }
      }
    },
    unavailableKinds: [...new Set(loaded.flatMap((page) => page.unavailableKinds))],
    unsupportedKinds: [...new Set(loaded.flatMap((page) => page.unsupportedKinds))],
  }
}

function pagesRead(
  queryClient: QueryClient,
  kinds: readonly string[],
  feed: DiscoveryFeed,
  scope?: string,
): number {
  let count = 1
  while (
    count < LAST_PAGE &&
    queryClient.getQueryData(discoverRequestableQuery(kinds, feed, count + 1, scope).queryKey) !==
      undefined
  ) {
    count += 1
  }
  return count
}
