import { useQuery } from '@tanstack/react-query'
import { createFileRoute, redirect, useRouter } from '@tanstack/react-router'
import { useEffect } from 'react'

import {
  isRequester,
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
  Record<StartPage, '/library' | '/wanted' | '/calendar' | '/queue' | '/requests'>
> = {
  calendar: '/calendar',
  discover: '/requests',
  library: '/library',
  queue: '/queue',
  wanted: '/wanted',
}

const localeQuery = (locale: LocaleTag | undefined) =>
  locale === undefined ? '' : `?locale=${locale}`

/**
 * The root address opens the reader's start page: the library unless they
 * chose another on Preferences, as Sonarr and Radarr open their
 * series and movie indexes. The route stays so old bookmarks, the brand link
 * and signing in resolve. A Requester's is their requests. A shared
 * pseudo-locale link (`/?locale=en-XA`) keeps its locale on the way.
 */
export const Route = createFileRoute('/')({
  validateSearch: (search: Record<string, unknown>): { locale?: LocaleTag } => {
    const locale = typeof search.locale === 'string' ? search.locale : undefined
    return isLocaleTag(locale) ? { locale } : {}
  },
  staticData: { requester: true },
  beforeLoad: ({ context, search }) => {
    // The root gate has already read the session, unless the host was silent.
    // Whose start page this is cannot be told then, so nobody is sent anywhere.
    const session = context.queryClient.getQueryData<Session>(sessionKey)
    if (session === undefined) return
    if (isRequester(session)) {
      throw redirect({ href: `/requests${localeQuery(search.locale)}`, replace: true })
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

/** Stands while the session is unknown, and runs the route again once it answers. */
function Waiting() {
  const known = useQuery(sessionQuery()).data !== undefined
  const router = useRouter()
  useEffect(() => {
    if (known) void router.invalidate()
  }, [known, router])
  return null
}
