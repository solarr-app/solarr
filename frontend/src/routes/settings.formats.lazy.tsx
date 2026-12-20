import { createLazyFileRoute } from '@tanstack/react-router'

import { FormatsPage } from '../features/formats-page'

export const Route = createLazyFileRoute('/settings/formats')({
  component: FormatsPage,
})
