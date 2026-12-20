import { createFileRoute } from '@tanstack/react-router'

import { qualityDefinitionsQuery, qualitySizesQuery } from '../api/queries'

export const Route = createFileRoute('/settings/quality-sizes')({
  // Both reads are prefetched: a size row names a definition, so the page would
  // otherwise render host ids until the second read landed.
  loader: ({ context }) => {
    void context.queryClient.prefetchQuery(qualitySizesQuery())
    void context.queryClient.prefetchQuery(qualityDefinitionsQuery())
  },
  staticData: { titleKey: 'page.settings.qualitySizes.title' },
})
