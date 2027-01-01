import { useQuery } from '@tanstack/react-query'
import { useLocation } from '@tanstack/react-router'
import type { ProviderKind } from '../api/providers'
import { sessionQuery, type Permission } from '../api/queries'
import type { MessageKey } from '../i18n/catalog'
import { useTranslate } from '../i18n/i18n-context'
import { SectionNav } from './section-nav'

export type SettingsRoute =
  | '/settings/media-management'
  | '/settings/metadata-sources'
  | '/settings/tags'
  | '/settings/indexers'
  | '/settings/download-clients'
  | '/settings/profiles'
  | '/settings/formats'
  | '/settings/quality-sizes'
  | '/settings/requests'
  | '/settings/users'
  | '/settings/media-servers'
  | '/settings/connect'
  | '/settings/general'

export type SettingsSection = {
  id: string
  to: SettingsRoute
  titleKey: MessageKey
  descriptionKey: MessageKey
  /** Listed only for a role holding this (ADR-0054). */
  permission?: Permission
}

export type SettingsGroup = {
  id: string
  titleKey: MessageKey
  descriptionKey: MessageKey
  sections: readonly SettingsSection[]
}

/**
 * The configuration sections, grouped into six domain-natural areas:
 *
 * - Media: where files live, how titles are named/identified, and tags.
 * - Acquisition: indexers and download clients (with their schedules/handling).
 * - Quality: profiles, custom formats, and quality size limits.
 * - Household: requests (enable switch, default limits, destinations) and users.
 * - Integrations: media servers and notifications (Connect).
 * - General: optional media shelves and the host API key.
 *
 * Shared by the settings landing page, sidebar sub-navigation, command palette
 * and section tab bar so they can never disagree about what configuration exists.
 */
export const settingsGroups: readonly SettingsGroup[] = [
  {
    descriptionKey: 'settings.group.media.description',
    id: 'media',
    sections: [
      {
        descriptionKey: 'settings.section.mediaManagement.description',
        id: 'media-management',
        titleKey: 'settings.section.mediaManagement',
        to: '/settings/media-management',
      },
      {
        descriptionKey: 'providers.kind.metadataProvider.description',
        id: 'metadata-sources',
        titleKey: 'providers.kind.metadataProvider',
        to: '/settings/metadata-sources',
      },
      {
        descriptionKey: 'settings.section.tags.description',
        id: 'tags',
        titleKey: 'settings.section.tags',
        to: '/settings/tags',
      },
    ],
    titleKey: 'settings.group.media',
  },
  {
    descriptionKey: 'settings.group.acquisition.description',
    id: 'acquisition',
    sections: [
      {
        descriptionKey: 'providers.kind.indexer.description',
        id: 'indexers',
        titleKey: 'providers.kind.indexer',
        to: '/settings/indexers',
      },
      {
        descriptionKey: 'providers.kind.downloadClient.description',
        id: 'download-clients',
        titleKey: 'providers.kind.downloadClient',
        to: '/settings/download-clients',
      },
    ],
    titleKey: 'settings.group.acquisition',
  },
  {
    descriptionKey: 'settings.group.quality.description',
    id: 'quality',
    sections: [
      {
        descriptionKey: 'settings.section.profiles.description',
        id: 'profiles',
        titleKey: 'settings.section.profiles',
        to: '/settings/profiles',
      },
      {
        descriptionKey: 'settings.section.formats.description',
        id: 'formats',
        titleKey: 'settings.section.formats',
        to: '/settings/formats',
      },
      {
        descriptionKey: 'settings.section.qualitySizes.description',
        id: 'quality-sizes',
        titleKey: 'settings.section.qualitySizes',
        to: '/settings/quality-sizes',
      },
    ],
    titleKey: 'settings.group.quality',
  },
  {
    descriptionKey: 'settings.group.household.description',
    id: 'household',
    sections: [
      {
        descriptionKey: 'settings.section.requests.description',
        id: 'requests',
        permission: 'settings.manage',
        titleKey: 'settings.section.requests',
        to: '/settings/requests',
      },
      {
        descriptionKey: 'settings.section.users.description',
        id: 'users',
        permission: 'users.manage',
        titleKey: 'settings.section.users',
        to: '/settings/users',
      },
    ],
    titleKey: 'settings.group.household',
  },
  {
    descriptionKey: 'settings.group.integrations.description',
    id: 'integrations',
    sections: [
      {
        descriptionKey: 'providers.kind.mediaServer.description',
        id: 'media-servers',
        titleKey: 'providers.kind.mediaServer',
        to: '/settings/media-servers',
      },
      {
        descriptionKey: 'providers.kind.notifier.description',
        id: 'connect',
        titleKey: 'providers.kind.notifier',
        to: '/settings/connect',
      },
    ],
    titleKey: 'settings.group.integrations',
  },
  {
    descriptionKey: 'settings.group.general.description',
    id: 'general',
    sections: [
      {
        // Host-wide settings: optional shelves and the API key (ADR-0066).
        descriptionKey: 'settings.section.general.description',
        id: 'general',
        permission: 'settings.manage',
        titleKey: 'settings.section.general',
        to: '/settings/general',
      },
    ],
    titleKey: 'settings.group.general',
  },
]

/**
 * The groups a role holding `permissions` may open, each with only the
 * sections it may open; a group left with none is not shown at all.
 */
export function visibleSettingsGroups(
  groups: readonly SettingsGroup[],
  permissions: readonly Permission[],
): readonly SettingsGroup[] {
  return groups
    .map((group) => ({
      ...group,
      sections: group.sections.filter(
        (section) => section.permission === undefined || permissions.includes(section.permission),
      ),
    }))
    .filter((group) => group.sections.length > 0)
}

/** The groups the signed-in role may open. */
export function useSettingsGroups(): readonly SettingsGroup[] {
  const session = useQuery(sessionQuery())
  return visibleSettingsGroups(settingsGroups, session.data?.permissions ?? [])
}

/**
 * The Settings section that configures each plugin kind.
 *
 * Every kind is its own section, named as Sonarr and Radarr name theirs
 * (Indexers, Download clients, Connect…), because someone looking for their
 * download client looks for that word, not for "Providers". All five render
 * the one kind-driven providers page; only the address differs.
 */
export const providerSectionRoutes: Readonly<Record<ProviderKind, SettingsRoute>> = {
  'download-client': '/settings/download-clients',
  indexer: '/settings/indexers',
  'media-server': '/settings/media-servers',
  'metadata-provider': '/settings/metadata-sources',
  notifier: '/settings/connect',
}

/** Whether `pathname` is one of `group`'s sections, or below one. */
export function holdsPath(group: SettingsGroup, pathname: string): boolean {
  return group.sections.some(
    (section) => pathname === section.to || pathname.startsWith(`${section.to}/`),
  )
}

export type CurrentSettingsSection = { group: SettingsGroup; section: SettingsSection }

/**
 * The group the reader is in, and the section within it, if any. Exact: no
 * section has pages below it, so an address beneath one is not that section.
 */
export function useCurrentSettingsSection(): CurrentSettingsSection | undefined {
  const groups = useSettingsGroups()
  const pathname = useLocation({ select: (location) => location.pathname })
  for (const group of groups) {
    const section = group.sections.find((candidate) => pathname === candidate.to)
    if (section !== undefined) return { group, section }
  }
  return undefined
}

/**
 * The current group's sections, from inside any of them.
 *
 * The sidebar names only the four groups beneath Settings, so moving between
 * the sections of one (profiles to formats) happens here, in one row above
 * the content. The group itself is named by the page heading, not the row:
 * a label among links read as one more link. Folded to icons, or below the
 * shell breakpoint, the sidebar names no groups either, and the row leads
 * with the way back to the index.
 */
export function SettingsNav({ withIndex }: Readonly<{ withIndex: boolean }>) {
  const t = useTranslate()
  const current = useCurrentSettingsSection()
  const siblings = current === undefined ? [] : current.group.sections
  const items = [
    ...(withIndex
      ? [{ exact: true, label: t('settings.allSections'), to: '/settings' as const }]
      : []),
    ...(siblings.length > 1
      ? siblings.map((section) => ({ label: t(section.titleKey), to: section.to }))
      : []),
  ]
  if (items.length === 0) return null
  return <SectionNav items={items} label={t('settings.sectionNavigation')} />
}
