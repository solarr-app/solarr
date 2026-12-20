import { createLazyFileRoute } from '@tanstack/react-router'

import { ParsePage } from '../features/parse-page'

export const Route = createLazyFileRoute('/system/parse')({
  component: ParsePage,
})
