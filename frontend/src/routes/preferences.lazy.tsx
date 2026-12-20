import { createLazyFileRoute } from '@tanstack/react-router'

import { InterfacePage } from '../features/interface-page'
import { useTranslate } from '../i18n/i18n-context'
import { AppearanceControls } from '../shell/appearance-controls'
import { Panel } from '../ui'

export const Route = createLazyFileRoute('/preferences')({
  component: PreferencesRoute,
})

/**
 * Every choice a reader makes for themselves. Appearance comes first because
 * it changes the instant it is picked and needs no account; the default views
 * below follow the account and need one, so a session without one still
 * finds theme and density here.
 */
function PreferencesRoute() {
  const t = useTranslate()
  return (
    <div className="grid gap-4">
      <Panel description={t('appearance.description')} title={t('appearance.title')}>
        <div className="max-w-md">
          <AppearanceControls />
        </div>
      </Panel>
      <InterfacePage />
    </div>
  )
}
