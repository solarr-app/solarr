import { useQuery } from '@tanstack/react-query'
import { createFileRoute, redirect, useRouter } from '@tanstack/react-router'
import { useEffect } from 'react'

import {
  isRequester,
  isSignedIn,
  resolvedStartPage,
  sessionKey,
  sessionQuery,
  type Session,
  type StartPage,
} from '../api/queries'
import { isLocaleTag, type LocaleTag } from '../i18n/locales'
import { librarySearchDefaults } from '../routing/state'

/** Where each start page a reader may choose lives. */
const startPaths: Readonly<
  Record<StartPage, '/library' | '/wanted' | '/calendar' | '/queue' | '/discover'>
> = {
  calendar: '/calendar',
  discover: '/discover',
  library: '/library',
  queue: '/queue',
  wanted: '/wanted',
}

const localeQuery = (locale: LocaleTag | undefined) =>
  locale === undefined ? '' : `?locale=${locale}`

/**
 * The root address opens the reader's start page: Automatic opens Discover once
 * local setup is complete and Library before then. The route stays so old
 * bookmarks and signing in resolve. A Requester lands on Discover. A shared
 * pseudo-locale link (`/?locale=en-XA`) keeps its locale on the way.
 */
export const Route = createFileRoute('/')({
  validateSearch: (search: Record<string, unknown>): { locale?: LocaleTag } => {
    const locale = typeof search.locale === 'string' ? search.locale : undefined
    return isLocaleTag(locale) ? { locale } : {}
  },
  staticData: { requester: true },
  beforeLoad: async ({ context, search }) => {
    const cached = context.queryClient.getQueryData<Session>(sessionKey)
    // Refresh the session when resolving Automatic landing (or before any
    // session is cached) so setup completion and account switches take effect.
    const needsFresh =
      cached === undefined ||
      (!isRequester(cached) && (cached.preferences?.startPage ?? null) === null)
    let session = cached
    if (needsFresh) {
      try {
        session = await context.queryClient.fetchQuery({ ...sessionQuery(), staleTime: 0 })
      } catch {
        // Without a cached session, stay on `/` so the root shell renders
        // UnreachableHost; with one, fall back rather than looping on Waiting.
        if (cached === undefined) return
      }
    }
    if (session === undefined || !isSignedIn(session)) return
    if (isRequester(session)) {
      throw redirect({ href: `/discover${localeQuery(search.locale)}`, replace: true })
    }
    const start = resolvedStartPage(session)
    if (start === 'library') {
      throw redirect({
        replace: true,
        search: { ...librarySearchDefaults, ...search },
        to: '/library',
      })
    }
    // Every other start page asks no question of its URL but the locale.
    throw redirect({ href: `${startPaths[start]}${localeQuery(search.locale)}`, replace: true })
  },
  component: Waiting,
})

/** Stands while the session is unknown, and runs the route again once accepted. */
function Waiting() {
  const session = useQuery(sessionQuery())
  const accepted = session.data !== undefined && isSignedIn(session.data) && !session.isError
  const router = useRouter()
  useEffect(() => {
    if (accepted) void router.invalidate()
  }, [accepted, router])
  return null
}
