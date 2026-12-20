import { createFileRoute, redirect } from '@tanstack/react-router'

import { sessionKey, type Session, type StartPage } from '../api/queries'
import { isLocaleTag, type LocaleTag } from '../i18n/locales'
import { librarySearchDefaults } from '../routing/state'

/** Where each start page a reader may choose lives. */
const startPaths: Readonly<Record<StartPage, '/library' | '/wanted' | '/calendar' | '/queue'>> = {
  calendar: '/calendar',
  library: '/library',
  queue: '/queue',
  wanted: '/wanted',
}

/**
 * The root address opens the reader's start page: the library unless they
 * chose another on Preferences, as Sonarr and Radarr open their
 * series and movie indexes. The route stays so old bookmarks, the brand link
 * and signing in resolve. A shared pseudo-locale link (`/?locale=en-XA`) keeps
 * its locale on the way.
 */
export const Route = createFileRoute('/')({
  validateSearch: (search: Record<string, unknown>): { locale?: LocaleTag } => {
    const locale = typeof search.locale === 'string' ? search.locale : undefined
    return isLocaleTag(locale) ? { locale } : {}
  },
  beforeLoad: ({ context, search }) => {
    // The root gate has already read the session.
    const session = context?.queryClient.getQueryData<Session>(sessionKey)
    const start = session?.preferences?.startPage ?? 'library'
    if (start === 'library') {
      throw redirect({
        replace: true,
        search: { ...librarySearchDefaults, ...search },
        to: '/library',
      })
    }
    // Every other start page asks no question of its URL but the locale.
    const locale = search.locale === undefined ? '' : `?locale=${search.locale}`
    throw redirect({ href: `${startPaths[start]}${locale}`, replace: true })
  },
})
