import { Link, useLocation } from '@tanstack/react-router'
import { createContext, useContext } from 'react'

import { holdsPath, useSettingsGroups } from '../features/settings-sections'
import { useTranslate } from '../i18n/i18n-context'
import { Icon, Tooltip, type IconName } from '../ui'
import type { NavigationSection } from './navigation'

const itemBase = [
  'flex min-w-0 items-center gap-3 rounded-md py-row',
  'text-body transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
].join(' ')

// Folded, an item is a square icon target centred in the rail; its label stays
// in the link as the accessible name and returns as a tooltip.
const shapes = { collapsed: 'justify-center px-0', expanded: 'px-3' } as const
const tones = {
  active: 'bg-surface-selected text-accent font-semibold ring-1 ring-inset ring-accent/20',
  // The entry above the current sub-item: placed, but only the sub-item is filled.
  parent: 'text-accent font-semibold hover:bg-surface-sunken',
  inactive: 'text-fg-secondary hover:bg-surface-sunken hover:text-fg',
} as const

const itemClass = (tone: keyof typeof tones, collapsed: boolean) =>
  `${itemBase} ${shapes[collapsed ? 'collapsed' : 'expanded']} ${tones[tone]}`

export const sectionIcons: Record<string, IconName> = {
  activity: 'queue',
  add: 'add',
  calendar: 'calendar',
  cleanup: 'cleanup',
  'component-states': 'settings',
  import: 'folder',
  library: 'library',
  requests: 'bookmark',
  settings: 'settings',
  system: 'server',
  wanted: 'wanted',
}

/**
 * Whether the wide sidebar is unfolded, and so lists the pages of the section
 * the reader is in beneath its entry. Folded to icons, or below the shell
 * breakpoint, it does not, and a page that relies on it carries its own row.
 */
export const SidebarListsSubpages = createContext(false)

export function useSidebarListsSubpages(): boolean {
  return useContext(SidebarListsSubpages)
}

export type NavProps = {
  sections: readonly NavigationSection[]
  onNavigate?: () => void
  /** Icons only, for the folded wide sidebar. */
  collapsed?: boolean
}

/** Whether the reader is on one of the pages an entry covers, or below one. */
function covering(section: NavigationSection, pathname: string): boolean {
  return (section.covers ?? []).some((path) => pathname === path || pathname.startsWith(`${path}/`))
}

export function Nav({ collapsed = false, onNavigate, sections }: NavProps) {
  const t = useTranslate()
  const pathname = useLocation({ select: (location) => location.pathname })
  if (sections.length === 0) return null
  return (
    <nav aria-label={t('shell.primaryNavigation')} className="min-w-0">
      <ul className="grid list-none gap-0.5 p-0">
        {sections.map((section) => {
          // Inside a section, the group beneath Settings is the current page.
          const listsGroups =
            section.id === 'settings' &&
            !collapsed &&
            (pathname === '/settings' || pathname.startsWith('/settings/'))
          const parent = listsGroups && pathname !== '/settings'
          return (
            <li className="min-w-0" key={section.id}>
              <Tooltip isDisabled={!collapsed} label={t(section.labelKey)} trigger="element">
                <Link
                  // Below Settings the group is current, so Settings is active
                  // only on its own index and is drawn as the group's parent.
                  activeOptions={{ exact: parent }}
                  activeProps={{ className: itemClass('active', collapsed) }}
                  // An entry covering several pages is current on each of them,
                  // not only on the one its link opens.
                  inactiveProps={
                    parent
                      ? { className: itemClass('parent', collapsed) }
                      : covering(section, pathname)
                        ? { 'aria-current': 'page', className: itemClass('active', collapsed) }
                        : { className: itemClass('inactive', collapsed) }
                  }
                  onClick={onNavigate}
                  to={section.to}
                >
                  <Icon className="size-5 shrink-0" name={sectionIcons[section.id] ?? 'library'} />
                  <span className={collapsed ? 'sr-only' : undefined}>{t(section.labelKey)}</span>
                </Link>
              </Tooltip>
              {listsGroups ? <SettingsGroups onNavigate={onNavigate} /> : null}
            </li>
          )
        })}
      </ul>
    </nav>
  )
}

const subItemTones = {
  active: 'bg-surface-selected text-accent font-semibold',
  inactive: 'text-fg-secondary hover:bg-surface-sunken hover:text-fg',
} as const
const subItemBase = [
  'flex min-w-0 rounded-md py-1 ps-11 pe-3 text-body-sm',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
].join(' ')

/**
 * Settings' four groups beneath its entry while the reader is in Settings. Each opens its
   first section and stays current on all of
 * them; the sections themselves are the row above a section page's content,
 * so the sidebar never nests a third level. The groups and what a role may
 * open come from the one list the settings index also draws.
 */
function SettingsGroups({ onNavigate }: Readonly<{ onNavigate: (() => void) | undefined }>) {
  const t = useTranslate()
  const groups = useSettingsGroups()
  const pathname = useLocation({ select: (location) => location.pathname })
  return (
    <ul aria-label={t('settings.groupNavigation')} className="grid list-none gap-0.5 p-0 pt-1">
      {groups.map((group) => {
        const first = group.sections[0]
        if (first === undefined) return null
        const current = holdsPath(group, pathname)
        return (
          <li className="min-w-0" key={group.id}>
            <Link
              {...(current ? { 'aria-current': 'page' as const } : {})}
              className={`${subItemBase} ${subItemTones[current ? 'active' : 'inactive']}`}
              onClick={onNavigate}
              to={first.to}
            >
              <span className="min-w-0 truncate">{t(group.titleKey)}</span>
            </Link>
          </li>
        )
      })}
    </ul>
  )
}
