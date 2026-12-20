import { createFileRoute } from '@tanstack/react-router'

import { providerKinds, type ProviderKind } from '../api/providers'
import { providerSectionRoutes } from '../features/settings-sections'
import { isLocaleTag, type LocaleTag } from '../i18n/locales'
import { movedTo } from '../routing/moved'
import { memberOf } from '../routing/search'

export type ProvidersSearch = { kind: ProviderKind; locale?: LocaleTag }

/**
 * The old catch-all providers page, kept as an address.
 *
 * Each plugin kind is now its own Settings section, but bookmarks and
 * links still say `/settings/providers?kind=…`. The kind picks the section; no
 * kind, or one this client does not know, opens indexers as the page did. A
 * shared pseudo-locale link (`&locale=en-XA`) keeps its locale on the way.
 */
export const Route = createFileRoute('/settings/providers')({
  validateSearch: (search: Record<string, unknown>): ProvidersSearch => {
    const kind = memberOf(providerKinds, search.kind) ?? 'indexer'
    const locale = typeof search.locale === 'string' ? search.locale : undefined
    return isLocaleTag(locale) ? { kind, locale } : { kind }
  },
  beforeLoad: ({ search }) => movedTo(providerSectionRoutes[search.kind]).beforeLoad({ search }),
})
