import { Outlet, createFileRoute, useMatch } from '@tanstack/react-router'

import {
  SettingsNav,
  useCurrentSettingsSection,
  type CurrentSettingsSection,
} from '../features/settings-sections'
import { useTranslate } from '../i18n/i18n-context'
import { useSidebarListsSubpages } from '../shell/nav'
import { useStatePageTitle } from '../shell/page-title'
import { usePermission } from '../shell/permissions'

/**
 * The configuration section.
 *
 * The landing page at `/settings` is `settings.index`. Unfolded, the sidebar
 * lists Settings' four groups beneath its entry; a section page is headed by
 * its group ("Essentials") over a tab bar of the group's sections, so the
 * section is named once, by the current tab, and where the reader is never
 * depends on a label among links. The landing page needs neither: its
 * grouped cards are that navigation, with room to say what each is for.
 */
export const Route = createFileRoute('/settings')({
  component: SettingsSection,
})

function SettingsSection() {
  const t = useTranslate()
  // Configuration is an administrator's (ADR-0054). Another role reaching a
  // section directly may read it; each page leaves out its writes, and this
  // says why once rather than leaving the missing buttons unexplained.
  const canManage = usePermission('settings.manage')
  const onLanding = useMatch({ from: '/settings/', shouldThrow: false }) !== undefined
  const sidebarLists = useSidebarListsSubpages()
  return (
    <div className="grid min-w-0 gap-4">
      <SectionTitle />
      {onLanding ? null : <SettingsNav withIndex={!sidebarLists} />}
      {canManage ? null : (
        <p className="rounded-sm border border-border bg-surface-sunken p-panel text-body-sm text-fg-secondary">
          {t('access.settingsReadOnly')}
        </p>
      )}
      <Outlet />
    </div>
  )
}

/**
 * A section page's heading is its group; the browser tab, which has no tab
 * bar beside it, names the section too. Mounted only inside a section, so an
 * address that is none (Not found) keeps the title it states.
 */
function SectionTitle() {
  const current = useCurrentSettingsSection()
  return current === undefined ? null : <StateSectionTitle {...current} />
}

function StateSectionTitle({ group, section }: Readonly<CurrentSettingsSection>) {
  const t = useTranslate()
  const groupTitle = t(group.titleKey)
  const sectionTitle = t(section.titleKey)
  useStatePageTitle(groupTitle, {
    tab:
      group.sections.length === 1 && groupTitle === sectionTitle
        ? groupTitle
        : t('settings.tabTitle', { group: groupTitle, section: sectionTitle }),
  })
  return null
}
