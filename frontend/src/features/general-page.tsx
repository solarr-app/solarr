import { useQuery } from '@tanstack/react-query'
import { useId, useState } from 'react'

import { apiKeyQuery, useRegenerateApiKey, type ApiKey } from '../api/api-key'
import { useSwitchMediaKind, useUpdateRequestDefaults } from '../api/mutations'
import {
  allMediaKindsQuery,
  mediaKindsQuery,
  qualityProfilesQuery,
  requestDefaultsQuery,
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
import { useSavedDraft } from './saved-draft'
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
  if (!canManage) return <RoleRefusal title={t('settings.section.general')} />
  return (
    <div className="grid gap-4">
      <OptionalKinds />
      <RequestDefaultsPanel />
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

/** One switch for each kind that can be off; nothing on a host with none. */
function OptionalKinds() {
  const t = useTranslate()
  const query = useQuery(allMediaKindsQuery())
  const optional = query.data?.filter((kind) => kind.optional)
  if (optional?.length === 0) return null
  return (
    <Panel title={t('settings.section.general')} titleHidden>
      <ReadState
        data={optional}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('mediaKind.pending')}
      >
        {(kinds) => kinds.map((kind) => <KindSwitch key={kind.id} kind={kind} />)}
      </ReadState>
    </Panel>
  )
}

function KindSwitch({ kind }: Readonly<{ kind: MediaKindRow }>) {
  const t = useTranslate()
  const save = useSwitchMediaKind()
  const described = useId()
  const [enabled, setEnabled] = useSavedDraft(kind.enabled)
  const changed = enabled !== kind.enabled
  return (
    <form
      className="grid max-w-md gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (save.isPending || !changed) return
        save.mutate({ enabled, owner: kind.id })
      }}
    >
      <div className="grid gap-1">
        <Checkbox
          aria-describedby={described}
          isDisabled={save.isPending}
          isSelected={enabled}
          label={optionalKindLabel(t, kind.id)}
          onChange={setEnabled}
        />
        <p className="text-body-sm text-fg-muted" id={described}>
          {optionalKindHint(t, kind.id)}
        </p>
      </div>
      <WriteState
        error={save.error}
        failedTitle={t('mediaKind.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('mediaKind.saved') : null}
        subject={t('mediaKind.save.subject')}
      />
      <div className="flex">
        <Button isDisabled={!changed} isPending={save.isPending} type="submit" variant="primary">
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
  const save = useUpdateRequestDefaults()
  const [drafts, setDrafts] = useState<Readonly<Record<string, DefaultDraft>>>({})
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<{ error: Error; name: string } | null>(null)
  const [saved, setSaved] = useState(false)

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

  const setDraft = (draftKey: string, next: DefaultDraft) => {
    setSaved(false)
    setSaveError(null)
    setDrafts((current) => ({ ...current, [draftKey]: next }))
  }

  const selects = (
    pair: (typeof rows)[number]['own'],
    folderLabel: string,
    profileLabel: string,
  ) => (
    <div className="grid gap-3 sm:grid-cols-2">
      <Select
        isDisabled={saving}
        label={folderLabel}
        onChange={(folder) => setDraft(pair.draftKey, { ...pair.current, folder })}
        options={pair.folderOptions}
        value={pair.current.folder}
      />
      <Select
        isDisabled={saving}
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
      onSubmit={async (event) => {
        event.preventDefault()
        if (saving || !hasChanges) return
        setSaving(true)
        setSaveError(null)
        setSaved(false)
        let name = ''
        try {
          for (const pair of changedPairs) {
            name = pair.name
            await save.mutateAsync({
              kind: pair.kind,
              profileKey: pair.current.profile === UNSET ? null : pair.current.profile,
              rootFolderKey: pair.current.folder === UNSET ? null : pair.current.folder,
              variant: pair.variant,
            })
            setDrafts((current) => {
              const { [pair.draftKey]: _, ...rest } = current
              return rest
            })
          }
          setSaved(true)
        } catch (error) {
          setSaveError({
            error: error instanceof Error ? error : new Error(String(error)),
            name,
          })
        } finally {
          setSaving(false)
        }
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
        error={saveError?.error ?? null}
        errorInPlace
        failedTitle={t('requests.defaults.save.failed', { kind: saveError?.name ?? '' })}
        floating
        isPending={saving}
        onDismiss={() => setSaveError(null)}
        outcome={saved ? t('requests.defaults.saved') : null}
        subject={t('requests.defaults.save.subject')}
      />
      <div className="flex">
        <Button isDisabled={!hasChanges} isPending={saving} type="submit" variant="primary">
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
