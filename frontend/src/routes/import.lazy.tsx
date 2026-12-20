import { createLazyFileRoute } from '@tanstack/react-router'

import { ImportPage } from '../features/import-page'

export const Route = createLazyFileRoute('/import')({
  component: ImportPage,
})
