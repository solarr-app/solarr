import { createLazyFileRoute } from '@tanstack/react-router'

import { ProvidersPage } from '../features/providers-page'
import { SceneNumberingPanel } from '../features/scene-numbering-panel'

export const Route = createLazyFileRoute('/settings/metadata-sources')({
  component: MetadataSourcesRoute,
})

function MetadataSourcesRoute() {
  return (
    <div className="grid gap-4">
      <ProvidersPage kind="metadata-provider" />
      <SceneNumberingPanel />
    </div>
  )
}
