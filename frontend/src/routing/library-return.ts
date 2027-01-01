import type { InterfacePreferences } from '../api/queries'
import { librarySorts } from '../features/filters'
import { resolveLibrary, type LibraryLink } from './remembered'
import { memberOf, optionalFlag, optionalText, positiveIntegers } from './search'
import { libraryViews } from './state'

/**
 * The library's URL state, validated, with what the reader remembers left
 * absent (ADR-0068): `resolveLibrary` fills it in. The route and the scroll key
 * read the same value, so two URLs that ask the same question are the same view.
 */
export function validateLibrarySearch(search: Record<string, unknown>): LibraryLink {
  return {
    // Without a direction, `resolveLibrary` keeps an old `sort=missing` link
    // most missing first and every other sort ascending.
    descending: optionalFlag(search.descending),
    tagIds: positiveIntegers(search.tagIds),
    // Absent means the account's saved columns; present, the link's.
    hidden: optionalText(search.hidden),
    kind: optionalText(search.kind),
    monitored: optionalFlag(search.monitored),
    missingOnly: optionalFlag(search.missingOnly),
    cutoffUnmet: optionalFlag(search.cutoffUnmet),
    numberingSuggested: optionalFlag(search.numberingSuggested),
    query: optionalText(search.query),
    sort: memberOf(librarySorts, search.sort),
    // Absent (or unreadable) is not a layout: the route fills in the one the
    // reader last chose, so a bare link means "my view" (ADR-0068).
    view: memberOf(libraryViews, search.view),
  }
}

const libraryPath = /^\/library\/?$/u

/**
 * Where the router files a page's scroll position.
 *
 * The router's own key is the history entry, so only back and forward found
 * the library where the reader left it: the sidebar's Library is a new entry,
 * and it landed at the top of a list the reader had scrolled hundreds of titles
 * into. The library is keyed by the question it answers instead, so returning
 * to the same view by any route returns to the same place, and a different
 * filter or order still starts at the top. Every other page keeps the router's
 * key.
 *
 * The key is the view the page draws: the link's, else what the reader
 * remembers, else the built-in one (ADR-0068). So a bare link and a link
 * naming the remembered view are the same view and share a place.
 */
export function scrollRestorationKey(
  location: {
    pathname: string
    href: string
    search: Record<string, unknown>
    state: { __TSR_key?: string }
  },
  preferences: InterfacePreferences | null = null,
  enabledKinds?: readonly string[],
): string {
  if (libraryPath.test(location.pathname)) {
    const search = resolveLibrary(
      validateLibrarySearch(location.search),
      preferences?.pages?.library,
      preferences?.libraryLayout ?? null,
      enabledKinds,
    )
    return `/library?${JSON.stringify(search)}`
  }
  return location.state.__TSR_key ?? location.href
}
