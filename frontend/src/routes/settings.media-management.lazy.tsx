import { createLazyFileRoute } from '@tanstack/react-router'

import { ExtraFilesPanel } from '../features/extra-files-panel'
import { MediaAnalysisPanel } from '../features/media-analysis-panel'
import { NamingPage } from '../features/naming-page'
import { RootFoldersPage } from '../features/root-folders-page'
import { SeasonPacksPanel } from '../features/season-packs-panel'
import { UnmonitorDeletedPanel } from '../features/unmonitor-deleted-panel'

export const Route = createLazyFileRoute('/settings/media-management')({
  component: MediaManagementRoute,
})

/**
 * Where content is filed and how it is named, on one page as Sonarr's and
 * Radarr's Media Management has them: both are decided once, together, when
 * a host is set up.
 */
function MediaManagementRoute() {
  return (
    <div className="grid gap-4">
      {/* System's storage guidance links here by name; clear of the sticky bar. */}
      <div className="scroll-mt-[calc(var(--shell-bar-h,3.5rem)+1rem)]" id="root-folders">
        <RootFoldersPage />
      </div>
      <NamingPage />
      <UnmonitorDeletedPanel />
      <SeasonPacksPanel />
      <ExtraFilesPanel />
      <MediaAnalysisPanel />
    </div>
  )
}
