import { Outlet, createFileRoute } from '@tanstack/react-router'

import { SystemNav } from '../features/system-page'

/**
 * The host's own pages: Status (is anything broken, how full is it, what is
 * it) and Events (what it has been saying), as Sonarr and Radarr split System.
 * Parse a release sits beside them: it configures nothing, and someone
 * diagnosing a bad match looks here. Tasks joins when there is a view
 * of scheduled work to show.
 */
export const Route = createFileRoute('/system')({
  component: SystemSection,
  staticData: { titleKey: 'page.system.title' },
})

function SystemSection() {
  return (
    <div className="grid gap-4">
      <SystemNav />
      <Outlet />
    </div>
  )
}
