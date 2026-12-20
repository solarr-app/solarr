import { createLazyFileRoute } from '@tanstack/react-router'

import { TagsPage } from '../features/tags-page'

export const Route = createLazyFileRoute('/settings/tags')({
  component: TagsPage,
})
