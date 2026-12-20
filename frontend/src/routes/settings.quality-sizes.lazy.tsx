import { createLazyFileRoute } from '@tanstack/react-router'

import { QualitySizesPage } from '../features/quality-sizes-page'

export const Route = createLazyFileRoute('/settings/quality-sizes')({
  component: QualitySizesPage,
})
