import type { Permission } from '../api/queries'
import type { MessageKey } from '../i18n/catalog'

/** Routes that exist today. Anything else is not linkable yet, by type. */
export type SectionRoute =
  | '/add'
  | '/blocklist'
  | '/calendar'
  | '/cleanup'
  | '/component-states'
  | '/history'
  | '/import'
  | '/library'
  | '/queue'
  | '/requests'
  | '/settings'
  | '/system'
  | '/unused-downloads'
  | '/wanted'

export type NavigationSection = {
  id: string
  labelKey: MessageKey
  to: SectionRoute
  /**
   * Every page the entry stands for, when it is more than its own address.
   * Activity is one entry over Downloads, History and Blocklist, so it stays
   * the current section on any of them, as Sonarr's and Radarr's does.
   */
  covers?: readonly SectionRoute[]
  /** Shown only to a role holding this; a section whose whole job it is. */
  permission?: Permission
}

export type NavigationOptions = {
  includeComponentStates?: boolean
  /** Include the admin Requests section once a Requester or a request exists. */
  includeRequests?: boolean
}

/**
 * The operator's daily loop, in the order it is walked: what exists, what
 * needs attention, what is coming, what is moving, what happened, how it is
 * configured. The library comes first because it is the home. Movies and
 * series are facets inside these sections rather than a parallel set of them.
 *
 * Downloads, History and Blocklist are one Activity entry, opening on
 * Downloads, with the three as tabs inside it. Sonarr and Radarr group
 * them the same way (`PageSidebar` links Activity to `/activity/queue` with
 * Queue, History and Blocklist under it), which is what explains History: it
 * sits beside the queue it records.
 */
export function navigationSections(options: NavigationOptions = {}): readonly NavigationSection[] {
  const sections: NavigationSection[] = [
    { id: 'library', labelKey: 'nav.library', to: '/library' },
    { id: 'wanted', labelKey: 'nav.wanted', to: '/wanted' },
    { id: 'add', labelKey: 'nav.add', permission: 'library.manage', to: '/add' },
    { id: 'import', labelKey: 'nav.import', permission: 'library.manage', to: '/import' },
    { id: 'calendar', labelKey: 'nav.calendar', to: '/calendar' },
    {
      covers: ['/queue', '/history', '/blocklist', '/unused-downloads'],
      id: 'activity',
      labelKey: 'nav.activity',
      to: '/queue',
    },
    { id: 'cleanup', labelKey: 'nav.cleanup', to: '/cleanup' },
    ...(options.includeRequests
      ? [
          {
            id: 'requests',
            labelKey: 'nav.requests',
            permission: 'requests.view',
            to: '/requests',
          } satisfies NavigationSection,
        ]
      : []),
    { id: 'settings', labelKey: 'nav.settings', permission: 'settings.manage', to: '/settings' },
    { id: 'system', labelKey: 'nav.system', to: '/system' },
  ]
  if (options.includeComponentStates ?? false) {
    sections.push({
      id: 'component-states',
      labelKey: 'nav.componentStates',
      to: '/component-states',
    })
  }
  return sections
}

/** Development builds also show the component gallery; a release does not. */
export function defaultNavigationSections(
  options: Omit<NavigationOptions, 'includeComponentStates'> = {},
): readonly NavigationSection[] {
  return navigationSections({ ...options, includeComponentStates: import.meta.env.DEV })
}

/** All a Requester is offered; their own pages, not the operator's loop. */
const requesterSections: readonly NavigationSection[] = [
  { id: 'requests', labelKey: 'nav.requests', to: '/requests' },
  { id: 'calendar', labelKey: 'nav.calendar', to: '/calendar' },
]

/**
 * The sections a role can use (ADR-0054).
 *
 * Adding and importing are nothing but writes, and configuration is an
 * administrator's, so a role without the permission is not offered the way
 * in. The pages still answer a direct visit; the host still refuses the write.
 */
export function permittedSections(
  sections: readonly NavigationSection[],
  permissions: readonly Permission[],
  options: { requestsEnabled?: boolean } = {},
): readonly NavigationSection[] {
  if (permissions.includes('requests.own')) {
    return options.requestsEnabled === false ? [] : requesterSections
  }
  return sections.filter(
    (section) => section.permission === undefined || permissions.includes(section.permission),
  )
}
