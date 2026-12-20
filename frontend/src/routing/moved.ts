import { redirect } from '@tanstack/react-router'

import { isLocaleTag, type LocaleTag } from '../i18n/locales'

export type MovedSearch = { locale?: LocaleTag }

/**
 * An address a page used to live at, kept so bookmarks and old links land.
 *
 * Replace, so Back does not bounce through the old address. A shared
 * pseudo-locale link (`?locale=en-XA`) keeps its locale on the way, as the old
 * providers address does; anything else in the query belonged to the old page.
 */
export function movedTo(href: string) {
  return {
    validateSearch: (search: Record<string, unknown>): MovedSearch => {
      const locale = typeof search.locale === 'string' ? search.locale : undefined
      return isLocaleTag(locale) ? { locale } : {}
    },
    beforeLoad: ({ search }: { search: MovedSearch }): never => {
      const query = search.locale === undefined ? '' : `?locale=${search.locale}`
      throw redirect({ href: `${href}${query}`, replace: true })
    },
  }
}
