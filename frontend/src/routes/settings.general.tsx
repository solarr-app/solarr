import { createFileRoute, redirect } from '@tanstack/react-router'

import { isLocaleTag, type LocaleTag } from '../i18n/locales'

export const Route = createFileRoute('/settings/general')({
  validateSearch: (search: Record<string, unknown>): { locale?: LocaleTag } => {
    const locale = typeof search.locale === 'string' ? search.locale : undefined
    return isLocaleTag(locale) ? { locale } : {}
  },
  beforeLoad: ({ location, search }) => {
    if (location.hash.replace(/^#/, '') === 'requests') {
      const query = search.locale === undefined ? '' : `?locale=${search.locale}`
      throw redirect({ href: `/settings/requests${query}#destinations`, replace: true })
    }
  },
  staticData: { titleKey: 'page.settings.general.title' },
})
