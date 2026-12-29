import { useQueries, useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'

import type { ProviderKind } from '../api/providers'
import { providerInstancesQuery, rootFoldersQuery } from '../api/queries'
import { useTranslate } from '../i18n/i18n-context'
import type { MessageKey } from '../i18n/message-manifest'
import { usePermission } from '../shell/permissions'
import { Icon, Panel } from '../ui'
import { profilesFor, useShownProfiles } from './media-kinds'
import { providerSectionRoutes } from './settings-sections'

type SetupStep = {
  id: 'root-folder' | 'quality-profile' | ProviderKind
  done: boolean
  label: MessageKey
}

const providerSteps: readonly { kind: ProviderKind; label: MessageKey }[] = [
  { kind: 'metadata-provider', label: 'setup.metadata' },
  { kind: 'indexer', label: 'setup.indexer' },
  { kind: 'download-client', label: 'setup.downloadClient' },
]

/**
 * What a host still needs before it can add and download titles.
 *
 * Read from the host's own lists (root folders, profiles, providers), never
 * guessed: `null` until every read has answered, so a slow or failed read
 * never shows a finished host as unfinished, or the other way round.
 */
export function useSetupReadiness(enabled = true): readonly SetupStep[] | null {
  const folders = useQuery({ ...rootFoldersQuery(), enabled })
  const profiles = useShownProfiles(enabled)
  const providers = useQueries({
    queries: providerSteps.map((step) => ({ ...providerInstancesQuery(step.kind), enabled })),
  })
  if (
    folders.data === undefined ||
    profiles.data === undefined ||
    providers.some((read) => read.data === undefined)
  ) {
    return null
  }
  return [
    { done: folders.data.length > 0, id: 'root-folder', label: 'setup.rootFolder' },
    // Adding a title asks for one of its own quality type, and a new host has none.
    // The profile audiobooks bring does not serve films.
    {
      done:
        profiles.data.length > 0 &&
        [...profiles.off.shownDomains].every(
          (domain) => profilesFor(profiles.data ?? [], domain).length > 0,
        ),
      id: 'quality-profile',
      label: 'setup.qualityProfile',
    },
    ...providerSteps.map((step, index) => ({
      done: (providers[index]?.data ?? []).some((instance) => instance.enabled),
      id: step.kind,
      label: step.label,
    })),
  ]
}

function StepLink({ step }: Readonly<{ step: SetupStep }>) {
  const t = useTranslate()
  const className = 'text-accent underline'
  const to =
    step.id === 'root-folder'
      ? '/settings/media-management'
      : step.id === 'quality-profile'
        ? '/settings/profiles'
        : providerSectionRoutes[step.id]
  return (
    <Link className={className} to={to}>
      {t(step.label)}
    </Link>
  )
}

/**
 * The setup checklist, on the library and the settings landing page, drawn
 * only while something required is missing, and only for a role that can do
 * something about it.
 */
export function SetupChecklist() {
  const t = useTranslate()
  const canConfigure = usePermission('settings.manage')
  // Nothing to read for a role the checklist is not shown to.
  const steps = useSetupReadiness(canConfigure)
  if (!canConfigure || steps === null || steps.every((step) => step.done)) return null
  return (
    <Panel description={t('setup.description')} title={t('setup.title')}>
      {/* role restores list semantics that list-none removes in Safari. */}
      <ol className="grid list-none gap-2 p-0" data-testid="setup-checklist" role="list">
        {steps.map((step) => (
          <li className="flex items-center gap-2 text-body" data-done={step.done} key={step.id}>
            {step.done ? (
              <>
                <Icon className="size-4 shrink-0 text-status-ok" name="check" />
                <span className="text-fg-secondary">{t(step.label)}</span>
                <span className="sr-only">, {t('setup.done')}</span>
              </>
            ) : (
              <>
                <span
                  aria-hidden="true"
                  className="size-4 shrink-0 rounded-full border-2 border-border-strong"
                />
                <StepLink step={step} />
                <span className="sr-only">, {t('setup.notDone')}</span>
              </>
            )}
          </li>
        ))}
      </ol>
    </Panel>
  )
}
