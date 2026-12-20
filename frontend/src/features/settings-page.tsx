import { Link } from '@tanstack/react-router'

import { useTranslate } from '../i18n/i18n-context'
import { useSettingsGroups } from './settings-sections'
import { SetupChecklist } from './setup-readiness'
import { Panel } from '../ui'

/**
 * The way in to configuration.
 *
 * Separate sections rather than one long page: root folders, profiles, formats
 * and each plugin kind are separate decisions made at separate times, and a
 * person who came to add an indexer should not have to scroll past quality
 * arithmetic to reach it. Each plugin kind is its own card under the name
 * Sonarr and Radarr give it, and each card says what the section is for.
 *
 * The cards are grouped in setup order, and while the host still cannot add
 * and download titles the setup checklist leads the page: a first-run
 * administrator comes here, and should not have to work out which sections
 * matter first.
 */
export function SettingsPage() {
  const t = useTranslate()
  const groups = useSettingsGroups()
  return (
    <>
      <SetupChecklist />
      {groups.map((group) => (
        <Panel description={t(group.descriptionKey)} key={group.id} title={t(group.titleKey)}>
          <ul className="grid list-none gap-3 p-0 sm:grid-cols-2">
            {group.sections.map((section) => (
              <li className="min-w-0" key={section.id}>
                <Link
                  className="grid h-full gap-1 rounded-sm border border-border bg-surface-raised p-panel text-fg hover:bg-surface-sunken"
                  to={section.to}
                >
                  <span className="text-body font-semibold">{t(section.titleKey)}</span>{' '}
                  <span className="text-body-sm text-fg-muted">{t(section.descriptionKey)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </Panel>
      ))}
    </>
  )
}
