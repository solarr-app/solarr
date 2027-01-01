import type { UseQueryResult } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useId } from 'react'

import type { RequestAllowance, RequestAllowanceWrite } from '../api/accounts'
import type { RequestDefaultsRow } from '../api/reads'
import { useTranslate, type Translate } from '../i18n/i18n-context'
import { Checkbox, Select, TextField } from '../ui'
import { ReadState } from './read-state'
import { requestKindSwitchLabel } from './requests/request-status'

/** The host's own bound on a weekly limit. */
export const MAX_WEEKLY_LIMIT = 2 ** 31 - 1

export type RequestDefaultsRead = UseQueryResult<readonly RequestDefaultsRow[]>

export type AllowanceDraft = {
  kind: string
  allowed: boolean
  limit: string
  unlimited: boolean
}

/** Per-kind user draft supporting inheritance without materializing untouched kinds. */
export type UserAllowanceDraft = AllowanceDraft & {
  /** When true, this media kind inherits the live host default rather than storing an override. */
  useDefault: boolean
  /** Whether the host previously held an explicit override row for this kind. */
  wasOverride: boolean
}

export type BulkKindMode = 'unchanged' | 'default' | 'custom'

/** Per-kind bulk draft: unchanged leaves each selected user's current state alone. */
export type BulkAllowanceDraft = AllowanceDraft & {
  mode: BulkKindMode
}

export function parseLimit(raw: string): number | null {
  const trimmed = raw.trim()
  if (!/^\d+$/.test(trimmed)) return null
  const parsed = Number(trimmed)
  return parsed >= 1 && parsed <= MAX_WEEKLY_LIMIT ? parsed : null
}

export function isDraftLimitValid(entry: Pick<AllowanceDraft, 'limit' | 'unlimited'>): boolean {
  return entry.unlimited || parseLimit(entry.limit) !== null
}

export function buildHostDefaultDrafts(
  defaults: readonly RequestDefaultsRow[],
): readonly AllowanceDraft[] {
  return defaults.map(({ kind, newRequester }) => ({
    allowed: newRequester.allowed,
    kind,
    limit: String(newRequester.weeklyLimit ?? ''),
    unlimited: newRequester.weeklyLimit === null,
  }))
}

export function buildUserAllowanceDrafts(
  defaults: readonly RequestDefaultsRow[],
  existing: readonly RequestAllowance[] | null,
): readonly UserAllowanceDraft[] {
  return defaults.map(({ kind, newRequester }) => {
    const saved = existing?.find((entry) => entry.kind === kind)
    const isOverride = saved !== undefined && !saved.inherited
    const source = isOverride ? saved : newRequester
    return {
      allowed: source.allowed,
      kind,
      limit: String(source.weeklyLimit ?? newRequester.weeklyLimit ?? ''),
      unlimited: source.weeklyLimit === null,
      useDefault: !isOverride,
      wasOverride: isOverride,
    }
  })
}

export function buildBulkAllowanceDrafts(
  defaults: readonly RequestDefaultsRow[],
): readonly BulkAllowanceDraft[] {
  return defaults.map(({ kind, newRequester }) => ({
    allowed: newRequester.allowed,
    kind,
    limit: String(newRequester.weeklyLimit ?? ''),
    mode: 'unchanged',
    unlimited: newRequester.weeklyLimit === null,
  }))
}

export function areHostDefaultDraftsValid(drafts: readonly AllowanceDraft[]): boolean {
  return drafts.every(isDraftLimitValid)
}

export function areUserAllowanceDraftsValid(drafts: readonly UserAllowanceDraft[]): boolean {
  return drafts.every((entry) => entry.useDefault || isDraftLimitValid(entry))
}

export function areBulkAllowanceDraftsValid(drafts: readonly BulkAllowanceDraft[]): boolean {
  return drafts.every((entry) => entry.mode !== 'custom' || isDraftLimitValid(entry))
}

export function toAllowancePayload(drafts: readonly AllowanceDraft[]): RequestAllowanceWrite[] {
  return drafts.map((entry) => ({
    allowed: entry.allowed,
    kind: entry.kind,
    weeklyLimit: entry.unlimited ? null : parseLimit(entry.limit),
  }))
}

/**
 * Serialize per-user edits without materializing untouched inherited kinds.
 *
 * - For create/import (`forCreate=true`): sends only kinds switched to custom;
 *   returns `undefined` when every kind uses host defaults so zero override rows
 *   are stored.
 * - For update (`forCreate=false`): sends custom kinds in `requests` and kinds
 *   switched back from override to host default in `resetRequestKinds`.
 */
export function serializeUserAllowances(
  drafts: readonly UserAllowanceDraft[],
  existing: readonly RequestAllowance[] | null,
): {
  requests: RequestAllowanceWrite[] | undefined
  resetRequestKinds: string[] | undefined
} {
  const requests: RequestAllowanceWrite[] = []
  const resetRequestKinds: string[] = []
  for (const entry of drafts) {
    if (entry.useDefault) {
      if (entry.wasOverride) resetRequestKinds.push(entry.kind)
      continue
    }
    const nextLimit = entry.unlimited ? null : parseLimit(entry.limit)
    const saved = existing?.find((one) => one.kind === entry.kind)
    const unchangedOverride =
      entry.wasOverride &&
      saved !== undefined &&
      !saved.inherited &&
      saved.allowed === entry.allowed &&
      saved.weeklyLimit === nextLimit
    if (!unchangedOverride) {
      requests.push({
        allowed: entry.allowed,
        kind: entry.kind,
        weeklyLimit: nextLimit,
      })
    }
  }
  return {
    requests: requests.length > 0 ? requests : undefined,
    resetRequestKinds: resetRequestKinds.length > 0 ? resetRequestKinds : undefined,
  }
}

export function serializeCreateAllowances(
  drafts: readonly UserAllowanceDraft[],
): RequestAllowanceWrite[] | undefined {
  const custom = drafts.filter((entry) => !entry.useDefault)
  return custom.length > 0 ? toAllowancePayload(custom) : undefined
}

export function serializeBulkAllowances(drafts: readonly BulkAllowanceDraft[]): {
  requests: RequestAllowanceWrite[] | undefined
  resetRequestKinds: string[] | undefined
} {
  const requests: RequestAllowanceWrite[] = []
  const resetRequestKinds: string[] = []
  for (const entry of drafts) {
    if (entry.mode === 'default') {
      resetRequestKinds.push(entry.kind)
    } else if (entry.mode === 'custom') {
      requests.push({
        allowed: entry.allowed,
        kind: entry.kind,
        weeklyLimit: entry.unlimited ? null : parseLimit(entry.limit),
      })
    }
  }
  return {
    requests: requests.length > 0 ? requests : undefined,
    resetRequestKinds: resetRequestKinds.length > 0 ? resetRequestKinds : undefined,
  }
}

/** Compact one-line summary of allowances (e.g., "Movies 5/wk · TV 3/wk · Audiobooks off"). */
export function formatAllowanceEntry(
  t: Translate,
  entry: Pick<RequestAllowance, 'kind' | 'allowed' | 'weeklyLimit'>,
): string {
  const kind = requestKindSwitchLabel(t, entry.kind)
  if (!entry.allowed) return t('users.requests.summary.off', { kind })
  if (entry.weeklyLimit === null) return t('users.requests.summary.unlimited', { kind })
  return entry.kind === 'series'
    ? t('users.requests.summary.seasonsPerWeek', { count: entry.weeklyLimit, kind })
    : t('users.requests.summary.perWeek', { count: entry.weeklyLimit, kind })
}

export function formatAllowanceSummary(
  t: Translate,
  entries: readonly Pick<RequestAllowance, 'kind' | 'allowed' | 'weeklyLimit'>[],
): string {
  return entries.map((entry) => formatAllowanceEntry(t, entry)).join(' · ')
}

/** Host-wide default allowance rows edited on Settings → Household → Requests. */
export function HostDefaultAllowancesGrid({
  drafts,
  isDisabled,
  onChange,
  showProblems,
}: Readonly<{
  drafts: readonly AllowanceDraft[]
  isDisabled: boolean
  onChange: (next: readonly AllowanceDraft[]) => void
  showProblems: boolean
}>) {
  const t = useTranslate()
  const id = useId()
  const updateRow = (kind: string, patch: Partial<AllowanceDraft>) => {
    onChange(drafts.map((entry) => (entry.kind === kind ? { ...entry, ...patch } : entry)))
  }
  return (
    <fieldset className="grid min-w-0 gap-2 border-0 p-0">
      <legend className="sr-only">{t('requests.defaultLimits.title')}</legend>
      <div
        aria-hidden="true"
        className="hidden grid-cols-[minmax(0,1fr)_14rem_6rem] gap-3 text-label text-fg-secondary sm:grid"
      >
        <span>{t('users.requests.column.canRequest')}</span>
        <span>{t('users.requests.column.limit')}</span>
      </div>
      {drafts.map((entry) => {
        const kind = requestKindSwitchLabel(t, entry.kind)
        const seasons = entry.kind === 'series'
        const invalid = showProblems && !entry.unlimited && parseLimit(entry.limit) === null
        const problem = `${id}-${entry.kind}`
        return (
          <div
            className="grid items-center gap-2 border-b border-border/50 pb-2.5 last:border-b-0 last:pb-0 sm:grid-cols-[minmax(0,1fr)_14rem_6rem] sm:gap-3"
            key={entry.kind}
          >
            <Checkbox
              isDisabled={isDisabled}
              isSelected={entry.allowed}
              label={kind}
              onChange={(allowed) => updateRow(entry.kind, { allowed })}
            />
            <div className="flex items-center gap-2">
              <TextField
                {...(invalid ? { 'aria-describedby': problem } : {})}
                className="w-20 shrink-0"
                inputMode="numeric"
                isDisabled={isDisabled || entry.unlimited}
                isInvalid={invalid}
                label={
                  seasons
                    ? t('users.requests.limit.seasonsLabel', { kind })
                    : t('users.requests.limit.label', { kind })
                }
                labelHidden
                onChange={(limit) => updateRow(entry.kind, { limit })}
                type="number"
                validationBehavior="aria"
                value={entry.limit}
              />
              <span className="text-body-sm text-fg-secondary">
                {seasons
                  ? t('users.requests.unit.seasonsPerWeek', {
                      count: parseLimit(entry.limit) ?? 0,
                    })
                  : t('users.requests.unit.perWeek')}
              </span>
            </div>
            <Checkbox
              aria-label={t('users.requests.noLimit.label', { kind })}
              isDisabled={isDisabled}
              isSelected={entry.unlimited}
              label={t('users.requests.noLimit')}
              onChange={(unlimited) => updateRow(entry.kind, { unlimited })}
            />
            {invalid ? (
              <p className="text-body-sm text-status-critical sm:col-span-full" id={problem}>
                {t('users.requests.limit.invalid', { max: String(MAX_WEEKLY_LIMIT) })}
              </p>
            ) : null}
          </div>
        )
      })}
    </fieldset>
  )
}

/**
 * Per-user allowance editor with per-kind Host default vs Custom controls.
 *
 * Leaving a media kind on "Host default" never materializes an override row.
 */
export function UserAllowancesFields({
  defaults,
  drafts,
  isDisabled,
  onChange,
  onFollowSetupLink,
  showProblems,
}: Readonly<{
  defaults: RequestDefaultsRead
  drafts: readonly UserAllowanceDraft[] | null
  isDisabled: boolean
  onChange: (next: readonly UserAllowanceDraft[]) => void
  onFollowSetupLink: () => void
  showProblems: boolean
}>) {
  const t = useTranslate()
  const id = useId()
  return (
    <ReadState
      data={drafts ?? undefined}
      error={defaults.error}
      isPending={defaults.isPending}
      onRetry={() => void defaults.refetch()}
      subject={t('users.requests.pending')}
    >
      {(rows) => {
        const updateRow = (kind: string, patch: Partial<UserAllowanceDraft>) => {
          onChange(rows.map((entry) => (entry.kind === kind ? { ...entry, ...patch } : entry)))
        }
        const defaultsByKind = new Map(
          (defaults.data ?? []).map((one) => [one.kind, one.newRequester]),
        )
        const unset = rows
          .filter((entry) => {
            const effectiveAllowed = entry.useDefault
              ? (defaultsByKind.get(entry.kind)?.allowed ?? false)
              : entry.allowed
            return (
              effectiveAllowed &&
              defaults.data?.some((one) => one.kind === entry.kind && !one.setUp)
            )
          })
          .map((entry) => requestKindSwitchLabel(t, entry.kind))
        return (
          <div className="grid gap-3">
            <fieldset className="grid min-w-0 gap-3 border-0 p-0">
              <legend className="text-label font-medium text-fg-secondary">
                {t('users.requests.column.canRequest')}
              </legend>
              {rows.map((entry) => {
                const kind = requestKindSwitchLabel(t, entry.kind)
                const seasons = entry.kind === 'series'
                const hostDefault = defaultsByKind.get(entry.kind)
                const invalid =
                  showProblems &&
                  !entry.useDefault &&
                  !entry.unlimited &&
                  parseLimit(entry.limit) === null
                const problem = `${id}-${entry.kind}`
                return (
                  <div
                    className="grid gap-2 border-b border-border/50 pb-3 last:border-b-0 last:pb-0"
                    key={entry.kind}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-body font-medium text-fg">{kind}</span>
                      <Checkbox
                        aria-label={t('users.requests.useDefault.label', { kind })}
                        isDisabled={isDisabled}
                        isSelected={entry.useDefault}
                        label={t('users.requests.useDefault')}
                        onChange={(useDefault) => {
                          if (!useDefault && hostDefault !== undefined && entry.useDefault) {
                            updateRow(entry.kind, {
                              allowed: hostDefault.allowed,
                              limit: String(hostDefault.weeklyLimit ?? ''),
                              unlimited: hostDefault.weeklyLimit === null,
                              useDefault: false,
                            })
                          } else {
                            updateRow(entry.kind, { useDefault })
                          }
                        }}
                      />
                    </div>
                    {entry.useDefault ? (
                      <p className="text-body-sm text-fg-muted">
                        {hostDefault === undefined
                          ? null
                          : t('users.requests.inheritingHint', {
                              value: formatAllowanceEntry(t, {
                                allowed: hostDefault.allowed,
                                kind: entry.kind,
                                weeklyLimit: hostDefault.weeklyLimit,
                              }),
                            })}
                      </p>
                    ) : (
                      <div className="grid items-center gap-2 sm:grid-cols-[minmax(0,1fr)_13rem_6rem] sm:gap-3">
                        <Checkbox
                          isDisabled={isDisabled}
                          isSelected={entry.allowed}
                          label={t('users.requests.allowed.label', { kind })}
                          onChange={(allowed) => updateRow(entry.kind, { allowed })}
                        />
                        <div className="flex items-center gap-2">
                          <TextField
                            {...(invalid ? { 'aria-describedby': problem } : {})}
                            className="w-20 shrink-0"
                            inputMode="numeric"
                            isDisabled={isDisabled || entry.unlimited}
                            isInvalid={invalid}
                            label={
                              seasons
                                ? t('users.requests.limit.seasonsLabel', { kind })
                                : t('users.requests.limit.label', { kind })
                            }
                            labelHidden
                            onChange={(limit) => updateRow(entry.kind, { limit })}
                            type="number"
                            validationBehavior="aria"
                            value={entry.limit}
                          />
                          <span className="text-body-sm text-fg-secondary">
                            {seasons
                              ? t('users.requests.unit.seasonsPerWeek', {
                                  count: parseLimit(entry.limit) ?? 0,
                                })
                              : t('users.requests.unit.perWeek')}
                          </span>
                        </div>
                        <Checkbox
                          aria-label={t('users.requests.noLimit.label', { kind })}
                          isDisabled={isDisabled}
                          isSelected={entry.unlimited}
                          label={t('users.requests.noLimit')}
                          onChange={(unlimited) => updateRow(entry.kind, { unlimited })}
                        />
                      </div>
                    )}
                    {invalid ? (
                      <p className="text-body-sm text-status-critical" id={problem}>
                        {t('users.requests.limit.invalid', { max: String(MAX_WEEKLY_LIMIT) })}
                      </p>
                    ) : null}
                  </div>
                )
              })}
            </fieldset>
            {unset.length === 0 ? null : (
              <p className="text-body-sm text-fg-secondary">
                {t('users.requests.setupNeeded', { kinds: unset.join(', ') })}{' '}
                <Link
                  className="text-accent underline"
                  hash="destinations"
                  onClick={onFollowSetupLink}
                  to="/settings/requests"
                >
                  {t('users.requests.setupLink')}
                </Link>
              </p>
            )}
          </div>
        )
      }}
    </ReadState>
  )
}

/** Per-kind 3-state editor for bulk Requester edits (Keep existing / Host default / Custom). */
export function BulkAllowancesFields({
  defaults,
  drafts,
  isDisabled,
  onChange,
  showProblems,
}: Readonly<{
  defaults: RequestDefaultsRead
  drafts: readonly BulkAllowanceDraft[] | null
  isDisabled: boolean
  onChange: (next: readonly BulkAllowanceDraft[]) => void
  showProblems: boolean
}>) {
  const t = useTranslate()
  const id = useId()
  return (
    <ReadState
      data={drafts ?? undefined}
      error={defaults.error}
      isPending={defaults.isPending}
      onRetry={() => void defaults.refetch()}
      subject={t('users.requests.pending')}
    >
      {(rows) => {
        const updateRow = (kind: string, patch: Partial<BulkAllowanceDraft>) => {
          onChange(rows.map((entry) => (entry.kind === kind ? { ...entry, ...patch } : entry)))
        }
        const defaultsByKind = new Map(
          (defaults.data ?? []).map((one) => [one.kind, one.newRequester]),
        )
        const modeOptions: readonly { id: BulkKindMode; label: string }[] = [
          { id: 'unchanged', label: t('users.bulk.mode.unchanged') },
          { id: 'default', label: t('users.bulk.mode.default') },
          { id: 'custom', label: t('users.bulk.mode.custom') },
        ]
        return (
          <fieldset className="grid min-w-0 gap-3 border-0 p-0">
            <legend className="sr-only">{t('users.bulk.title')}</legend>
            {rows.map((entry) => {
              const kind = requestKindSwitchLabel(t, entry.kind)
              const seasons = entry.kind === 'series'
              const hostDefault = defaultsByKind.get(entry.kind)
              const invalid =
                showProblems &&
                entry.mode === 'custom' &&
                !entry.unlimited &&
                parseLimit(entry.limit) === null
              const problem = `${id}-${entry.kind}`
              return (
                <div
                  className="grid gap-2 border-b border-border/50 pb-3 last:border-b-0 last:pb-0"
                  key={entry.kind}
                >
                  <div className="grid items-center gap-2 sm:grid-cols-[minmax(0,1fr)_13rem]">
                    <span className="text-body font-medium text-fg">{kind}</span>
                    <Select
                      isDisabled={isDisabled}
                      label={t('users.bulk.kindAction.label', { kind })}
                      labelHidden
                      onChange={(mode) => updateRow(entry.kind, { mode })}
                      options={modeOptions}
                      value={entry.mode}
                    />
                  </div>
                  {entry.mode === 'default' && hostDefault !== undefined ? (
                    <p className="text-body-sm text-fg-muted">
                      {t('users.requests.inheritingHint', {
                        value: formatAllowanceEntry(t, {
                          allowed: hostDefault.allowed,
                          kind: entry.kind,
                          weeklyLimit: hostDefault.weeklyLimit,
                        }),
                      })}
                    </p>
                  ) : null}
                  {entry.mode === 'custom' ? (
                    <div className="grid items-center gap-2 sm:grid-cols-[minmax(0,1fr)_13rem_6rem] sm:gap-3">
                      <Checkbox
                        isDisabled={isDisabled}
                        isSelected={entry.allowed}
                        label={t('users.requests.allowed.label', { kind })}
                        onChange={(allowed) => updateRow(entry.kind, { allowed })}
                      />
                      <div className="flex items-center gap-2">
                        <TextField
                          {...(invalid ? { 'aria-describedby': problem } : {})}
                          className="w-20 shrink-0"
                          inputMode="numeric"
                          isDisabled={isDisabled || entry.unlimited}
                          isInvalid={invalid}
                          label={
                            seasons
                              ? t('users.requests.limit.seasonsLabel', { kind })
                              : t('users.requests.limit.label', { kind })
                          }
                          labelHidden
                          onChange={(limit) => updateRow(entry.kind, { limit })}
                          type="number"
                          validationBehavior="aria"
                          value={entry.limit}
                        />
                        <span className="text-body-sm text-fg-secondary">
                          {seasons
                            ? t('users.requests.unit.seasonsPerWeek', {
                                count: parseLimit(entry.limit) ?? 0,
                              })
                            : t('users.requests.unit.perWeek')}
                        </span>
                      </div>
                      <Checkbox
                        aria-label={t('users.requests.noLimit.label', { kind })}
                        isDisabled={isDisabled}
                        isSelected={entry.unlimited}
                        label={t('users.requests.noLimit')}
                        onChange={(unlimited) => updateRow(entry.kind, { unlimited })}
                      />
                    </div>
                  ) : null}
                  {invalid ? (
                    <p className="text-body-sm text-status-critical" id={problem}>
                      {t('users.requests.limit.invalid', { max: String(MAX_WEEKLY_LIMIT) })}
                    </p>
                  ) : null}
                </div>
              )
            })}
          </fieldset>
        )
      }}
    </ReadState>
  )
}
