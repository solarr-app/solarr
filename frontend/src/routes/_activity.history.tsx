import { createFileRoute } from '@tanstack/react-router'

import { optionalText, pageNumber } from '../routing/search'
import type { AcquisitionSearch } from '../routing/state'

export const Route = createFileRoute('/_activity/history')({
  validateSearch: (search: Record<string, unknown>): AcquisitionSearch => ({
    page: pageNumber(search.page),
    state: optionalText(search.state),
    target: optionalText(search.target),
  }),
  staticData: { titleKey: 'page.history.title' },
})
