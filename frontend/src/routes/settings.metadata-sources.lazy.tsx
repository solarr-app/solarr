import { createLazyFileRoute } from '@tanstack/react-router'

import { ProvidersPage } from '../features/providers-page'
import { SceneNumberingPanel } from '../features/scene-numbering-panel'

export const Route = createLazyFileRoute('/settings/metadata-sources')({
  component: MetadataSourcesRoute,
})

function MetadataSourcesRoute() {
  return (
    <div className="grid min-w-0 gap-6">
      <ProvidersPage kind="metadata-provider" />
      <SceneNumberingPanel />
    </div>
  )
}
