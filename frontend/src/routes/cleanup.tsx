import { createFileRoute } from '@tanstack/react-router'

import type { CleanupLink } from '../routing/remembered'
import { memberOf, pageNumber } from '../routing/search'
import { cleanupPresets, cleanupSorts, cleanupStatuses } from '../routing/state'

export const Route = createFileRoute('/cleanup')({
  // Absent choices are the reader's remembered ones (ADR-0068), resolved by the page's route.
  validateSearch: (search: Record<string, unknown>): CleanupLink => ({
    direction:
      search.direction === 'desc' || search.direction === 'asc' ? search.direction : undefined,
    page: pageNumber(search.page),
    preset: memberOf(cleanupPresets, search.preset),
    sort: memberOf(cleanupSorts, search.sort),
    status: memberOf(cleanupStatuses, search.status),
  }),
  staticData: { titleKey: 'page.cleanup.title' },
})
