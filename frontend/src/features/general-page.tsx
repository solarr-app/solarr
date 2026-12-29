import { useQuery } from '@tanstack/react-query'
import { useId, useState } from 'react'

import { apiKeyQuery, useRegenerateApiKey, type ApiKey } from '../api/api-key'
import { useSwitchMediaKind } from '../api/mutations'
import { allMediaKindsQuery } from '../api/queries'
import type { MediaKindRow } from '../api/reads'
import { optionalKindHint, optionalKindLabel } from '../i18n/host-words'
import { useTranslate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Checkbox, ConfirmAction, Icon, Panel, Toast } from '../ui'
import { ReadState } from './read-state'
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
