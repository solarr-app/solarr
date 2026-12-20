import { createFileRoute } from '@tanstack/react-router'

import { optionalText, pageNumber } from '../routing/search'
import type { BlocklistSearch } from '../routing/state'

export const Route = createFileRoute('/_activity/blocklist')({
  validateSearch: (search: Record<string, unknown>): BlocklistSearch => ({
    page: pageNumber(search.page),
    target: optionalText(search.target),
  }),
  staticData: { titleKey: 'page.blocklist.title' },
})
