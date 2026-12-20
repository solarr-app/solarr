import { createLazyFileRoute } from '@tanstack/react-router'

import { TargetPage } from '../features/target-page'

export const Route = createLazyFileRoute('/library/$owner/$key')({
  component: TargetRoute,
})

function TargetRoute() {
  const { key, owner } = Route.useParams()
  return <TargetPage itemKey={key} owner={owner} />
}
