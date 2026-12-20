import { createFileRoute } from '@tanstack/react-router'

import { optionalText, pageNumber } from '../routing/search'
import type { AcquisitionSearch } from '../routing/state'

export const Route = createFileRoute('/_activity/queue')({
  validateSearch: (search: Record<string, unknown>): AcquisitionSearch => ({
    page: pageNumber(search.page),
    // The default view's own option name maps back to the default.
    state: optionalText(search.state) === 'unfinished' ? undefined : optionalText(search.state),
    target: optionalText(search.target),
  }),
  staticData: { titleKey: 'page.queue.title' },
})
