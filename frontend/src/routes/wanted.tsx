import { createFileRoute } from '@tanstack/react-router'

import type { WantedLink } from '../routing/remembered'
import { optionalFlag, optionalText, pageNumber } from '../routing/search'

export const Route = createFileRoute('/wanted')({
  validateSearch: (search: Record<string, unknown>): WantedLink => ({
    // Absent is the reader's remembered choice (ADR-0068).
    cutoffUnmet: optionalFlag(search.cutoffUnmet),
    kind: optionalText(search.kind),
    missingOnly: optionalFlag(search.missingOnly),
    page: pageNumber(search.page),
  }),
  staticData: { titleKey: 'page.wanted.title' },
})
