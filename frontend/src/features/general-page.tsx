import { useQuery } from '@tanstack/react-query'
import { useId, useState } from 'react'

import { apiKeyQuery, useRegenerateApiKey, type ApiKey } from '../api/api-key'
import { useSwitchMediaKind } from '../api/mutations'
import { allMediaKindsQuery } from '../api/queries'
import { optionalKindHint, optionalKindLabel } from '../i18n/host-words'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox, ConfirmAction, Icon, Toast } from '../ui'
import { ReadState } from './read-state'
import { RoleRefusal } from './role-refusal'
import { SettingsSplitSection } from './settings-layout'
import { WriteState } from './write-state'

/** As long as a generated key, so the mask says nothing about a custom one. */
const MASK = '•'.repeat(32)

/**
 * Host-wide settings an administrator keeps: optional media shelves and the
 * API key other apps connect with (ADR-0066).
 *
 * Household requests configuration lives on Settings → Household → Requests.
 */
export function GeneralPage() {
  const t = useTranslate()
  const canManage = usePermission('settings.manage')
  const query = useQuery({ ...apiKeyQuery(), enabled: canManage })
  if (!canManage) return <RoleRefusal title={t('settings.section.general')} />
  return (
    <div className="grid min-w-0 gap-6">
      <OptionalMediaShelves />
      <SettingsSplitSection description={t('apiKey.description')} title={t('apiKey.title')}>
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          subject={t('apiKey.pending')}
        >
          {(key) => <ApiKeyField apiKey={key} />}
        </ReadState>
      </SettingsSplitSection>
    </div>
  )
}

type FeatureOption = {
  id: string
  label: string
  hint: string
  enabled: boolean
  save: (enabled: boolean) => Promise<unknown>
}

/** Optional media shelves (such as Audiobooks) that can be switched on or off. */
function OptionalMediaShelves() {
  const t = useTranslate()
  const kindsQuery = useQuery(allMediaKindsQuery())
  const switchKind = useSwitchMediaKind()
  const options: readonly FeatureOption[] | undefined =
    kindsQuery.data !== undefined
      ? kindsQuery.data
          .filter((kind) => kind.optional)
          .map((kind) => ({
            enabled: kind.enabled,
            hint: optionalKindHint(t, kind.id),
            id: `kind:${kind.id}`,
            label: optionalKindLabel(t, kind.id),
            save: (enabled: boolean) => switchKind.mutateAsync({ enabled, owner: kind.id }),
          }))
      : undefined
  return (
    <SettingsSplitSection
      description={t('general.optionalMedia.description')}
      title={t('general.optionalMedia.title')}
    >
      <ReadState
        data={options}
        error={kindsQuery.error}
        isPending={kindsQuery.isPending}
        onRetry={() => void kindsQuery.refetch()}
        subject={t('mediaKind.pending')}
      >
        {(loaded) => <FeatureSwitchesForm options={loaded} />}
      </ReadState>
    </SettingsSplitSection>
  )
}

function FeatureSwitch({
  hint,
  isDisabled,
  isSelected,
  label,
  onChange,
}: Readonly<{
  hint: string
  isDisabled: boolean
  isSelected: boolean
  label: string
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
      className="grid max-w-lg gap-4"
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
    <div className="grid max-w-lg gap-4">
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
