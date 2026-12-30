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
  const [saveError, setSaveError] = useState<{ error: Error; kind: string } | null>(null)
  const [saved, setSaved] = useState(false)

  const folderPaths = new Set(folders.map((folder) => folder.path))
  const domainByKind = new Map(kinds.map((kind) => [kind.presentationKind, kind.qualityDomain]))
  const folderOptions = [
    { id: UNSET, label: t('requests.defaults.unset') },
    ...folders.map((folder) => ({
      id: folder.path,
      label: folder.name ? `${folder.name} (${folder.path})` : folder.path,
    })),
  ]

  const rows = defaults.map((entry) => {
    const domain = domainByKind.get(entry.kind)
    const domainProfiles =
      domain === undefined ? [] : profiles.filter((profile) => profile.domain === domain)
    const profileKeys = new Set(domainProfiles.map((profile) => profile.key))
    // A folder or profile deleted later reads as unset.
    const baseline: DefaultDraft = {
      folder:
        entry.rootFolderKey !== null && folderPaths.has(entry.rootFolderKey)
          ? entry.rootFolderKey
          : UNSET,
      profile:
        entry.profileKey !== null && profileKeys.has(entry.profileKey) ? entry.profileKey : UNSET,
    }
    const current = drafts[entry.kind] ?? baseline
    const changed = current.folder !== baseline.folder || current.profile !== baseline.profile
    return {
      baseline,
      changed,
      current,
      kind: entry.kind,
      profileOptions: [
        { id: UNSET, label: t('requests.defaults.unset') },
        ...domainProfiles.map((profile) => ({ id: profile.key, label: profile.name })),
      ],
    }
  })

  const changedRows = rows.filter((row) => row.changed)
  const hasChanges = changedRows.length > 0

  const setKindDraft = (kind: string, next: DefaultDraft) => {
    setSaved(false)
    setSaveError(null)
    setDrafts((current) => ({ ...current, [kind]: next }))
  }

  return (
    <form
      className="grid gap-4"
      onSubmit={async (event) => {
        event.preventDefault()
        if (saving || !hasChanges) return
        setSaving(true)
        setSaveError(null)
        setSaved(false)
        let kind = ''
        try {
          for (const row of changedRows) {
            kind = row.kind
            await save.mutateAsync({
              kind: row.kind,
              profileKey: row.current.profile === UNSET ? null : row.current.profile,
              rootFolderKey: row.current.folder === UNSET ? null : row.current.folder,
            })
            setDrafts((current) => {
              const { [row.kind]: _, ...rest } = current
              return rest
            })
          }
          setSaved(true)
        } catch (error) {
          setSaveError({
            error: error instanceof Error ? error : new Error(String(error)),
            kind,
          })
        } finally {
          setSaving(false)
        }
      }}
    >
      <div className="grid gap-4">
        {rows.map((row) => {
          const kindName = requestKindSwitchLabel(t, row.kind)
          return (
            <fieldset className="grid gap-2 border-0 p-0" key={row.kind}>
              <legend className="text-label font-medium text-fg">{kindName}</legend>
              <div className="grid gap-3 sm:grid-cols-2">
                <Select
                  isDisabled={saving}
                  label={t('requests.defaults.rootFolder.label', { kind: kindName })}
                  onChange={(folder) => setKindDraft(row.kind, { ...row.current, folder })}
                  options={folderOptions}
                  value={row.current.folder}
                />
                <Select
                  isDisabled={saving}
                  label={t('requests.defaults.profile.label', { kind: kindName })}
                  onChange={(profile) => setKindDraft(row.kind, { ...row.current, profile })}
                  options={row.profileOptions}
                  value={row.current.profile}
                />
              </div>
            </fieldset>
          )
        })}
      </div>
      <WriteState
        error={saveError?.error ?? null}
        errorInPlace
        failedTitle={t('requests.defaults.save.failed', {
          kind: saveError === null ? '' : requestKindSwitchLabel(t, saveError.kind),
        })}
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
