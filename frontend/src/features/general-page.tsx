import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useId, useState, type ReactNode } from 'react'

import { externalSignInSettingsQuery, importSourcesQuery } from '../api/accounts'
import { apiKeyQuery, useRegenerateApiKey, type ApiKey } from '../api/api-key'
import { useSwitchMediaKind, useSwitchRequests, useUpdateRequestDefaults } from '../api/mutations'
import {
  allMediaKindsQuery,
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
import { optionalKindHint, optionalKindLabel } from '../i18n/host-words'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox, ConfirmAction, Icon, Panel, Select, Toast } from '../ui'
import { ReadState } from './read-state'
import { requestKindSwitchLabel } from './requests/request-status'
import { RoleRefusal } from './role-refusal'
import { WriteState } from './write-state'

/** As long as a generated key, so the mask says nothing about a custom one. */
const MASK = '•'.repeat(32)

/**
 * Host-wide settings an administrator keeps: the optional media kinds, and the
 * API key other apps connect with (ADR-0066).
 *
 * The key is masked until asked for, so a shared screen does not give it
 * away, and copying it never needs it shown.
 */
export function GeneralPage() {
  const t = useTranslate()
  const canManage = usePermission('settings.manage')
  const query = useQuery({ ...apiKeyQuery(), enabled: canManage })
  const requestsEnabled = useQuery({ ...requestsEnabledQuery(), enabled: canManage })
  if (!canManage) return <RoleRefusal title={t('settings.section.general')} />
  return (
    <div className="grid gap-4">
      <OptionalFeatures requestsEnabled={requestsEnabled} />
      {requestsEnabled.data === true ? <RequestDefaultsPanel /> : null}
      <Panel description={t('apiKey.description')} title={t('apiKey.title')}>
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          subject={t('apiKey.pending')}
        >
          {(key) => <ApiKeyField apiKey={key} />}
        </ReadState>
      </Panel>
    </div>
  )
}

type FeatureOption = {
  id: string
  label: string
  hint: string
  enabled: boolean
  save: (enabled: boolean) => Promise<unknown>
  notice?: (selected: boolean) => ReactNode
}

/** One panel for optional features that can be switched on or off. */
function OptionalFeatures({
  requestsEnabled,
}: Readonly<{ requestsEnabled: UseQueryResult<boolean> }>) {
  const t = useTranslate()
  const canManageUsers = usePermission('users.manage')
  const kindsQuery = useQuery(allMediaKindsQuery())
  const importSources = useQuery({ ...importSourcesQuery(), enabled: canManageUsers })
  const autoSignIn = useQuery({ ...externalSignInSettingsQuery(), enabled: canManageUsers })
  const switchKind = useSwitchMediaKind()
  const switchRequests = useSwitchRequests()
  const enabledSources = (importSources.data ?? []).filter((source) => source.enabled)
  const serverLabel = enabledSources.length === 1 ? enabledSources[0]?.pluginDisplayName : null
  const showExternalNotice = canManageUsers && enabledSources.length > 0 && autoSignIn.data === true
  const error = kindsQuery.error ?? requestsEnabled.error
  const isPending = kindsQuery.isPending || requestsEnabled.isPending
  const options: readonly FeatureOption[] | undefined =
    kindsQuery.data !== undefined && requestsEnabled.data !== undefined
      ? [
          ...kindsQuery.data
            .filter((kind) => kind.optional)
            .map((kind) => ({
              enabled: kind.enabled,
              hint: optionalKindHint(t, kind.id),
              id: `kind:${kind.id}`,
              label: optionalKindLabel(t, kind.id),
              save: (enabled: boolean) => switchKind.mutateAsync({ enabled, owner: kind.id }),
            })),
          {
            enabled: requestsEnabled.data,
            hint: t('requests.beta.hint'),
            id: 'requests',
            label: t('requests.beta.label'),
            save: (enabled: boolean) => switchRequests.mutateAsync(enabled),
            notice: (selected: boolean) =>
              showExternalNotice && selected ? (
                <p className="text-body-sm text-status-attention" role="status">
                  {serverLabel
                    ? t('general.requests.externalNotice', { server: serverLabel })
                    : t('general.requests.externalNoticeGeneric')}{' '}
                  <Link className="text-accent underline" to="/settings/users">
                    {t('general.requests.externalNoticeLink')}
                  </Link>
                </p>
              ) : null,
          },
        ]
      : undefined
  return (
    <Panel title={t('settings.section.general')} titleHidden>
      <ReadState
        data={options}
        error={error}
        isPending={isPending}
        onRetry={() => {
          void kindsQuery.refetch()
          void requestsEnabled.refetch()
        }}
        subject={t('mediaKind.pending')}
      >
        {(loaded) => <FeatureSwitchesForm options={loaded} />}
      </ReadState>
    </Panel>
  )
}

function FeatureSwitch({
  hint,
  isDisabled,
  isSelected,
  label,
  notice,
  onChange,
}: Readonly<{
  hint: string
  isDisabled: boolean
  isSelected: boolean
  label: string
  notice?: ReactNode
  onChange: (enabled: boolean) => void
}>) {
  const described = useId()
  return (
    <div className="grid gap-1">
      <Checkbox
        aria-describedby={described}
        isDisabled={isDisabled}
        isSelected={isSelected}
        label={label}
        onChange={onChange}
      />
      <p className="text-body-sm text-fg-muted" id={described}>
        {hint}
      </p>
      {notice}
    </div>
  )
}

function FeatureSwitchesForm({ options }: Readonly<{ options: readonly FeatureOption[] }>) {
  const t = useTranslate()
  const [drafts, setDrafts] = useState<Readonly<Record<string, boolean>>>({})
  const [isPending, setIsPending] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const [isSuccess, setIsSuccess] = useState(false)

  const changed = options.filter((option) => {
    const draft = drafts[option.id]
    return draft !== undefined && draft !== option.enabled
  })
  const hasChanges = changed.length > 0

  const toggle = (id: string, saved: boolean, next: boolean) => {
    setError(null)
    setIsSuccess(false)
    setDrafts((current) => {
      if (next === saved) {
        const { [id]: _, ...rest } = current
        return rest
      }
      return { ...current, [id]: next }
    })
  }

  return (
    <form
      className="grid max-w-md gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (isPending || !hasChanges) return
        setIsPending(true)
        setError(null)
        setIsSuccess(false)
        void (async () => {
          try {
            for (const option of changed) {
              const next = drafts[option.id]
              if (next === undefined) continue
              await option.save(next)
              setDrafts((current) => {
                const { [option.id]: _, ...rest } = current
                return rest
              })
            }
            setIsSuccess(true)
          } catch (caught) {
            setError(caught instanceof Error ? caught : new Error(String(caught)))
          } finally {
            setIsPending(false)
          }
        })()
      }}
    >
      <div className="grid gap-4">
        {options.map((option) => {
          const selected = drafts[option.id] ?? option.enabled
          return (
            <FeatureSwitch
              hint={option.hint}
              isDisabled={isPending}
              isSelected={selected}
              key={option.id}
              label={option.label}
              notice={option.notice?.(selected)}
              onChange={(next) => toggle(option.id, option.enabled, next)}
            />
          )
        })}
      </div>
      <WriteState
        error={error}
        errorInPlace
        failedTitle={t('mediaKind.save.failed')}
        floating
        isPending={isPending}
        onDismiss={() => {
          setError(null)
          setIsSuccess(false)
        }}
        outcome={isSuccess ? t('mediaKind.saved') : null}
        subject={t('mediaKind.save.subject')}
      />
      <div className="flex">
        <Button isDisabled={!hasChanges} isPending={isPending} type="submit" variant="primary">
          {t('mediaKind.save')}
        </Button>
      </div>
    </form>
  )
}

const UNSET = ''

function RequestDefaultsPanel() {
  const t = useTranslate()
  const defaults = useQuery(requestDefaultsQuery())
  const folders = useQuery(rootFoldersQuery())
  const profiles = useQuery(qualityProfilesQuery())
  const kinds = useQuery(mediaKindsQuery())
  const error = defaults.error ?? folders.error ?? profiles.error ?? kinds.error
  const isPending = defaults.isPending || folders.isPending || profiles.isPending || kinds.isPending
  const data =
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
    <div className="scroll-mt-20" id="requests">
      <Panel description={t('requests.defaults.description')} title={t('requests.defaults.title')}>
        <ReadState
          data={data}
          error={error}
          isPending={isPending}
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
      </Panel>
    </div>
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
    // One pair of choices: the media type's own, or a variant's.
    const pair = (
      stored: Readonly<{ rootFolderKey: string | null; profileKey: string | null }>,
      emptyLabel: string,
      variant?: VariantName,
    ) => {
      const draftKey = variant === undefined ? entry.kind : `${entry.kind}.${variant}`
      // A folder or profile deleted later reads as unset.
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

function ApiKeyField({ apiKey }: Readonly<{ apiKey: ApiKey }>) {
  const t = useTranslate()
  const regenerate = useRegenerateApiKey()
  const [revealed, setRevealed] = useState(false)
  const [receipt, setReceipt] = useState<{ id: number; message: string } | null>(null)
  const announce = (message: string) =>
    setReceipt((current) => ({ id: (current?.id ?? 0) + 1, message }))

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(apiKey.value)
      announce(t('apiKey.copied'))
    } catch {
      announce(t('apiKey.copyFailed'))
    }
  }

  return (
    <div className="grid gap-4">
      <dl className="grid gap-1.5">
        <dt className="text-label text-fg-secondary">{t('apiKey.label')}</dt>
        <dd
          className="min-w-0 break-all rounded-sm border border-border bg-surface-sunken px-2.5 py-2 font-mono text-body"
          // The key is the value a person came for, not an id standing in for a name.
          data-identifiers="allowed"
          data-testid="api-key-value"
        >
          {revealed ? (
            apiKey.value
          ) : (
            <>
              <span aria-hidden="true">{MASK}</span>
              <span className="sr-only">{t('apiKey.hidden')}</span>
            </>
          )}
        </dd>
        <dd className="text-body-sm text-fg-muted">
          {apiKey.source === 'environment' ? t('apiKey.fromEnvironment') : t('apiKey.generated')}
        </dd>
      </dl>
      <div className="flex flex-wrap gap-2">
        {/* One name, its state in aria-pressed: a toggle never swaps to the opposite verb. */}
        <Button isSelected={revealed} onPress={() => setRevealed((shown) => !shown)}>
          {t('apiKey.show')}
        </Button>
        <Button onPress={() => void copy()}>
          <Icon className="size-4" name="copy" />
          {t('apiKey.copy')}
        </Button>
        {apiKey.source === 'generated' ? (
          <ConfirmAction
            confirmLabel={t('apiKey.regenerate.confirm')}
            isPending={regenerate.isPending}
            label={t('apiKey.regenerate')}
            onConfirm={() =>
              regenerate.mutate(undefined, {
                onSuccess: () => announce(t('apiKey.regenerated')),
              })
            }
            question={t('apiKey.regenerate.question')}
            tone="critical"
          >
            <p className="max-w-prose text-body text-fg-secondary">
              {t('apiKey.regenerate.warning')}
            </p>
          </ConfirmAction>
        ) : null}
      </div>
      <WriteState
        error={regenerate.error}
        failedTitle={t('apiKey.regenerate.failed')}
        isPending={regenerate.isPending}
        onDismiss={() => regenerate.reset()}
        outcome={null}
        subject={t('apiKey.regenerate.subject')}
      />
      {receipt === null ? null : <Toast key={receipt.id} message={receipt.message} />}
    </div>
  )
}
