import { Link } from '@tanstack/react-router'

import { useTranslate } from '../i18n/i18n-context'
import { Icon } from '../ui'
import { SettingsListSection } from './settings-layout'
import { useSettingsGroups } from './settings-sections'
import { SetupChecklist } from './setup-readiness'

/**
 * The flat way in to configuration.
 *
 * Each group sits directly on `bg-surface` separated by a quiet rule rather
 * than cards inside panels, led by the setup checklist while anything required
 * is missing.
 */
export function SettingsPage() {
  const t = useTranslate()
  const groups = useSettingsGroups()
  return (
    <div className="grid min-w-0 gap-6">
      <SetupChecklist />
      {groups.map((group) => (
        <SettingsListSection
          description={t(group.descriptionKey)}
          key={group.id}
          title={t(group.titleKey)}
        >
          <ul className="grid list-none gap-3 p-0 sm:grid-cols-2 lg:grid-cols-3">
            {group.sections.map((section) => (
              <li className="min-w-0" key={section.id}>
                <Link
                  className="group flex h-full items-start justify-between gap-3 rounded-md border border-border/75 bg-surface-raised/60 p-4 text-fg transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:border-border-strong hover:bg-surface-sunken"
                  to={section.to}
                >
                  <span className="grid min-w-0 gap-1">
                    <span className="text-body font-semibold">{t(section.titleKey)}</span>{' '}
                    <span className="text-body-sm text-fg-muted">{t(section.descriptionKey)}</span>
                  </span>
                  <Icon
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-fg-muted transition-transform ease-standard duration-[var(--solarr-duration-fast)] group-hover:translate-x-0.5 group-hover:text-fg rtl:rotate-180 rtl:group-hover:-translate-x-0.5"
                    name="chevron"
                  />
                </Link>
              </li>
            ))}
          </ul>
        </SettingsListSection>
      ))}
    </div>
  )
}
