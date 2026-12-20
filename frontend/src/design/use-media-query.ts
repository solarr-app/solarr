import { useCallback, useSyncExternalStore } from 'react'

/**
 * Reads a media query as React state.
 *
 * The shell needs the answer in JavaScript, not only in CSS, because the wide
 * navigation and the narrow drawer must never both exist in the document: two
 * navigation landmarks and two copies of the appearance controls would be
 * announced twice and would collide on their accessible names.
 *
 * The server snapshot is `false`, so the prerendered shell is the narrow layout
 * and hydration does not mismatch.
 */
export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (onStoreChange: () => void) => {
      const list = globalThis.matchMedia?.(query)
      list?.addEventListener('change', onStoreChange)
      return () => list?.removeEventListener('change', onStoreChange)
    },
    [query],
  )
  const getSnapshot = useCallback(() => globalThis.matchMedia?.(query).matches ?? false, [query])
  return useSyncExternalStore(subscribe, getSnapshot, () => false)
}

/** Dense data stops behaving like a table below the design-system breakpoint. */
export const narrowDataQuery = '(max-width: 47.999rem)'

/** Where a table with many operational columns stops fitting beside the sidebar. */
export const wideDataQuery = '(max-width: 79.999rem)'

/** The one shell breakpoint: below it, navigation collapses into a drawer. */
export const wideLayoutQuery = '(min-width: 64rem)'
