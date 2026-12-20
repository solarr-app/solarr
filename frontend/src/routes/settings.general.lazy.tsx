import { createLazyFileRoute } from '@tanstack/react-router'

import { GeneralPage } from '../features/general-page'

export const Route = createLazyFileRoute('/settings/general')({
  component: GeneralPage,
})
