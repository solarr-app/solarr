import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useId, useState } from 'react'

import { externalSignInSettingsQuery, importSourcesQuery, usersQuery } from '../api/accounts'
import {
  useSwitchRequests,
  useUpdateRequestDefaultAllowances,
  useUpdateRequestDefaults,
} from '../api/mutations'
import {
  mediaKindsQuery,
  qualityProfilesQuery,
  requestDefaultsQuery,
  requestsEnabledQuery,
  rootFoldersQuery,
} from '../api/queries'
import type {
  MediaKindRow,
  QualityProfileRow,
  RequestDefaultsRow,
  RootFolderRow,
} from '../api/reads'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox, Select } from '../ui'
import { ReadState } from './read-state'
import {
  areHostDefaultDraftsValid,
  buildHostDefaultDrafts,
  HostDefaultAllowancesGrid,
  parseLimit,
  toAllowancePayload,
  type AllowanceDraft,
} from './requester-allowances-fields'
import { requestKindSwitchLabel } from './requests/request-status'
import { RoleRefusal } from './role-refusal'
import { SettingsSplitSection } from './settings-layout'
import { WriteState } from './write-state'

const UNSET = ''

/**
 * Household request configuration: the requests toggle, host-wide default
 * request limits inherited by Requesters (ADR-0102), and default add
 * destinations shared by Discover quick-add and Household requests.
 */
export function RequestsSettingsPage() {
  const t = useTranslate()
  const canManage = usePermission('settings.manage')
  const canManageUsers = usePermission('users.manage')
  const requestsEnabled = useQuery({ ...requestsEnabledQuery(), enabled: canManage })
  const defaults = useQuery({ ...requestDefaultsQuery(), enabled: canManage })
  const folders = useQuery({ ...rootFoldersQuery(), enabled: canManage })
  const profiles = useQuery({ ...qualityProfilesQuery(), enabled: canManage })
  const kinds = useQuery({ ...mediaKindsQuery(), enabled: canManage })
  const users = useQuery({ ...usersQuery(), enabled: canManage && canManageUsers })
  const importSources = useQuery({ ...importSourcesQuery(), enabled: canManage && canManageUsers })
  const autoSignIn = useQuery({
    ...externalSignInSettingsQuery(),
    enabled: canManage && canManageUsers,
  })

  if (!canManage) return <RoleRefusal title={t('settings.section.requests')} />

  const enabledSources = (importSources.data ?? []).filter((source) => source.enabled)
  const serverLabel = enabledSources.length === 1 ? enabledSources[0]?.pluginDisplayName : null
  const showExternalNotice = canManageUsers && enabledSources.length > 0 && autoSignIn.data === true

  const requesters = (users.data ?? []).filter((user) => user.role === 'requester')
  const inheritingCount = requesters.filter((user) => user.usesDefaultRequests === true).length
  const customCount = requesters.filter((user) => user.usesDefaultRequests === false).length

  const destinationsError = defaults.error ?? folders.error ?? profiles.error ?? kinds.error
  const destinationsPending =
    defaults.isPending || folders.isPending || profiles.isPending || kinds.isPending
  const destinationsData =
    defaults.data !== undefined &&
    folders.data !== undefined &&
    profiles.data !== undefined &&
    kinds.data !== undefined
      ? {
          defaults: defaults.data,
          folders: folders.data,
          kinds: kinds.data,
          profiles: profiles.data,
        }
      : undefined

  return (
    <div className="grid min-w-0 gap-6">
      <SettingsSplitSection
        description={t('requests.beta.hint')}
        id="household-requests"
        title={t('requests.beta.label')}
      >
        <ReadState
          data={requestsEnabled.data}
          error={requestsEnabled.error}
          isPending={requestsEnabled.isPending}
          onRetry={() => void requestsEnabled.refetch()}
          subject={t('mediaKind.pending')}
        >
          {(enabled) => (
            <HouseholdRequestsSwitchForm
              enabled={enabled}
              serverLabel={serverLabel}
              showExternalNotice={showExternalNotice}
            />
          )}
        </ReadState>
      </SettingsSplitSection>

      <SettingsSplitSection
        description={t('requests.defaultLimits.description')}
        id="default-limits"
        title={t('requests.defaultLimits.title')}
      >
        <ReadState
          data={defaults.data}
          error={defaults.error}
          isPending={defaults.isPending}
          onRetry={() => void defaults.refetch()}
          pending="rows"
          subject={t('requests.defaultLimits.pending')}
        >
          {(loaded) => (
            <DefaultAllowancesForm
              canManageUsers={canManageUsers}
              customCount={customCount}
              defaults={loaded}
              hasUsersLoaded={users.data !== undefined}
              inheritingCount={inheritingCount}
            />
          )}
        </ReadState>
      </SettingsSplitSection>

      <SettingsSplitSection
        description={t('requests.defaults.description')}
        id="destinations"
        title={t('requests.defaults.title')}
      >
        <ReadState
          data={destinationsData}
          error={destinationsError}
          isPending={destinationsPending}
          onRetry={() => {
            void defaults.refetch()
            void folders.refetch()
            void profiles.refetch()
            void kinds.refetch()
          }}
          pending="rows"
          subject={t('requests.defaults.pending')}
        >
          {(loaded) => (
            <RequestDefaultsForm
              defaults={loaded.defaults}
              folders={loaded.folders}
              kinds={loaded.kinds}
              profiles={loaded.profiles}
            />
          )}
        </ReadState>
      </SettingsSplitSection>
    </div>
  )
}

function HouseholdRequestsSwitchForm({
  enabled,
  serverLabel,
  showExternalNotice,
}: Readonly<{
  enabled: boolean
  serverLabel: string | null | undefined
  showExternalNotice: boolean
}>) {
  const t = useTranslate()
  const switchRequests = useSwitchRequests()
  const [draft, setDraft] = useState<boolean | null>(null)
  const described = useId()
  const selected = draft ?? enabled
  const hasChanges = selected !== enabled

  return (
    <form
      className="grid max-w-lg gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (switchRequests.isPending || !hasChanges) return
        switchRequests.mutate(selected, {
          onSuccess: () => setDraft(null),
        })
      }}
    >
      <div className="grid gap-1.5">
        <Checkbox
          aria-describedby={described}
          isDisabled={switchRequests.isPending}
          isSelected={selected}
          label={t('requests.beta.label')}
          onChange={(next) => {
            switchRequests.reset()
            setDraft(next === enabled ? null : next)
          }}
        />
        <span className="sr-only" id={described}>
          {t('requests.beta.hint')}
        </span>
        {showExternalNotice && selected ? (
          <p className="text-body-sm text-status-attention" role="status">
            {serverLabel
              ? t('general.requests.externalNotice', { server: serverLabel })
              : t('general.requests.externalNoticeGeneric')}{' '}
            <Link className="text-accent underline" to="/settings/users">
              {t('general.requests.externalNoticeLink')}
            </Link>
          </p>
        ) : null}
      </div>
      <WriteState
        error={switchRequests.error}
        errorInPlace
        failedTitle={t('mediaKind.save.failed')}
        floating
        isPending={switchRequests.isPending}
        onDismiss={() => switchRequests.reset()}
        outcome={switchRequests.isSuccess ? t('mediaKind.saved') : null}
        subject={t('mediaKind.save.subject')}
      />
      <div className="flex">
        <Button
          isDisabled={!hasChanges}
          isPending={switchRequests.isPending}
          type="submit"
          variant="primary"
        >
          {t('mediaKind.save')}
        </Button>
      </div>
    </form>
  )
}

function DefaultAllowancesForm({
  canManageUsers,
  customCount,
  defaults,
  hasUsersLoaded,
  inheritingCount,
}: Readonly<{
  canManageUsers: boolean
  customCount: number
  defaults: readonly RequestDefaultsRow[]
  hasUsersLoaded: boolean
  inheritingCount: number
}>) {
  const t = useTranslate()
  const save = useUpdateRequestDefaultAllowances()
  const [edited, setEdited] = useState<readonly AllowanceDraft[] | null>(null)
  const [submitted, setSubmitted] = useState(false)
  const baseline = buildHostDefaultDrafts(defaults)
  const current = edited ?? baseline

  const changed = current.filter((entry) => {
    const saved = defaults.find((one) => one.kind === entry.kind)?.newRequester
    if (saved === undefined) return false
    const nextLimit = entry.unlimited ? null : parseLimit(entry.limit)
    return (
      entry.allowed !== saved.allowed ||
      entry.unlimited !== (saved.weeklyLimit === null) ||
      nextLimit !== saved.weeklyLimit
    )
  })
  const hasChanges = changed.length > 0
  const totalRequesters = inheritingCount + customCount

  return (
    <form
      className="grid gap-4"
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        if (save.isPending || !hasChanges) return
        setSubmitted(true)
        if (!areHostDefaultDraftsValid(current)) return
        save.mutate(toAllowancePayload(changed), {
          onSuccess: () => {
            setEdited(null)
            setSubmitted(false)
          },
        })
      }}
    >
      <HostDefaultAllowancesGrid
        drafts={current}
        isDisabled={save.isPending}
        onChange={(next) => {
          save.reset()
          setEdited(next)
        }}
        showProblems={submitted}
      />
      {canManageUsers && hasUsersLoaded && totalRequesters > 0 ? (
        <p className="text-body-sm text-fg-muted">
          {customCount > 0
            ? t('requests.defaultLimits.summaryWithCustom', {
                custom: customCount,
                inheriting: inheritingCount,
              })
            : t('requests.defaultLimits.summaryAllInheriting', { count: inheritingCount })}{' '}
          <Link className="text-accent underline" to="/settings/users">
            {t('requests.defaultLimits.manageUsers')}
          </Link>
        </p>
      ) : null}
      <WriteState
        error={save.error}
        errorInPlace
        failedTitle={t('requests.defaultLimits.save.failed')}
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('requests.defaultLimits.saved') : null}
        subject={t('requests.defaultLimits.save.subject')}
      />
      <div className="flex">
        <Button isDisabled={!hasChanges} isPending={save.isPending} type="submit" variant="primary">
          {t('requests.defaultLimits.save')}
        </Button>
      </div>
    </form>
  )
}

type DefaultDraft = { folder: string; profile: string }

/** The words of each variant the host may name. */
const VARIANT_WORDS = {
  anime: {
    folder: 'requests.variant.anime.rootFolder.label',
    name: 'requests.variant.anime.name',
    profile: 'requests.variant.anime.profile.label',
    title: 'requests.variant.anime.title',
  },
} as const

type VariantName = keyof typeof VARIANT_WORDS

function isVariantName(name: string): name is VariantName {
  return Object.hasOwn(VARIANT_WORDS, name)
}

function RequestDefaultsForm({
  defaults,
  folders,
  kinds,
  profiles,
}: Readonly<{
  defaults: readonly RequestDefaultsRow[]
  folders: readonly RootFolderRow[]
  kinds: readonly MediaKindRow[]
  profiles: readonly QualityProfileRow[]
}>) {
  const t = useTranslate()
  const [drafts, setDrafts] = useState<Readonly<Record<string, DefaultDraft>>>({})
  // A pair saved is the host's again; one that failed stays as typed.
  const save = useUpdateRequestDefaults((input) => {
    const draftKey = input.variant === undefined ? input.kind : `${input.kind}.${input.variant}`
    setDrafts((current) => {
      const { [draftKey]: _, ...rest } = current
      return rest
    })
  })

  const folderPaths = new Set(folders.map((folder) => folder.path))
  const domainByKind = new Map(kinds.map((kind) => [kind.presentationKind, kind.qualityDomain]))
  const folderChoices = folders.map((folder) => ({
    id: folder.path,
    label: folder.name ? `${folder.name} (${folder.path})` : folder.path,
  }))

  const rows = defaults.map((entry) => {
    const domain = domainByKind.get(entry.kind)
    const domainProfiles =
      domain === undefined ? [] : profiles.filter((profile) => profile.domain === domain)
    const profileKeys = new Set(domainProfiles.map((profile) => profile.key))
    const kindName = requestKindSwitchLabel(t, entry.kind)
    const pair = (
      stored: Readonly<{ rootFolderKey: string | null; profileKey: string | null }>,
      emptyLabel: string,
      variant?: VariantName,
    ) => {
      const draftKey = variant === undefined ? entry.kind : `${entry.kind}.${variant}`
      const baseline: DefaultDraft = {
        folder:
          stored.rootFolderKey !== null && folderPaths.has(stored.rootFolderKey)
            ? stored.rootFolderKey
            : UNSET,
        profile:
          stored.profileKey !== null && profileKeys.has(stored.profileKey)
            ? stored.profileKey
            : UNSET,
      }
      const current = drafts[draftKey] ?? baseline
      const empty = { id: UNSET, label: emptyLabel }
      return {
        changed: current.folder !== baseline.folder || current.profile !== baseline.profile,
        current,
        draftKey,
        folderOptions: [empty, ...folderChoices],
        kind: entry.kind,
        name: variant === undefined ? kindName : t(VARIANT_WORDS[variant].name),
        profileOptions: [
          empty,
          ...domainProfiles.map((profile) => ({ id: profile.key, label: profile.name })),
        ],
        variant,
      }
    }
    return {
      kindName,
      own: pair(entry, t('requests.defaults.unset')),
      variants: entry.variants.flatMap((stored) =>
        isVariantName(stored.variant)
          ? [
              {
                ...pair(stored, t('requests.defaults.sameAs', { kind: kindName }), stored.variant),
                words: VARIANT_WORDS[stored.variant],
              },
            ]
          : [],
      ),
    }
  })

  const changedPairs = rows
    .flatMap((row) => [row.own, ...row.variants])
    .filter((pair) => pair.changed)
  const hasChanges = changedPairs.length > 0

  const failed = save.error?.failed
  const failedName = changedPairs.find(
    (pair) => pair.kind === failed?.kind && pair.variant === failed.variant,
  )?.name

  const setDraft = (draftKey: string, next: DefaultDraft) => {
    save.reset()
    setDrafts((current) => ({ ...current, [draftKey]: next }))
  }

  const selects = (
    pair: (typeof rows)[number]['own'],
    folderLabel: string,
    profileLabel: string,
  ) => (
    <div className="grid gap-3 sm:grid-cols-2">
      <Select
        isDisabled={save.isPending}
        label={folderLabel}
        onChange={(folder) => setDraft(pair.draftKey, { ...pair.current, folder })}
        options={pair.folderOptions}
        value={pair.current.folder}
      />
      <Select
        isDisabled={save.isPending}
        label={profileLabel}
        onChange={(profile) => setDraft(pair.draftKey, { ...pair.current, profile })}
        options={pair.profileOptions}
        value={pair.current.profile}
      />
    </div>
  )

  return (
    <form
      className="grid gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (save.isPending || !hasChanges) return
        save.mutate(
          changedPairs.map((pair) => ({
            kind: pair.kind,
            profileKey: pair.current.profile === UNSET ? null : pair.current.profile,
            rootFolderKey: pair.current.folder === UNSET ? null : pair.current.folder,
            variant: pair.variant,
          })),
        )
      }}
    >
      <div className="grid gap-4">
        {rows.map((row) => (
          <fieldset className="grid gap-2 border-0 p-0" key={row.own.kind}>
            <legend className="mb-2 text-label font-medium text-fg">{row.kindName}</legend>
            {selects(
              row.own,
              t('requests.defaults.rootFolder.label', { kind: row.kindName }),
              t('requests.defaults.profile.label', { kind: row.kindName }),
            )}
            {row.variants.map((pair) => (
              <fieldset className="mt-1 grid gap-2 border-0 p-0" key={pair.draftKey}>
                <legend className="mb-2 text-label text-fg-secondary">{t(pair.words.title)}</legend>
                {selects(pair, t(pair.words.folder), t(pair.words.profile))}
              </fieldset>
            ))}
          </fieldset>
        ))}
      </div>
      <WriteState
        error={save.error}
        errorInPlace
        failedTitle={t('requests.defaults.save.failed', { kind: failedName ?? '' })}
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('requests.defaults.saved') : null}
        subject={t('requests.defaults.save.subject')}
      />
      <div className="flex">
        <Button isDisabled={!hasChanges} isPending={save.isPending} type="submit" variant="primary">
          {t('requests.defaults.save')}
        </Button>
      </div>
    </form>
  )
}
