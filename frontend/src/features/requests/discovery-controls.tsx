import { type RefObject, useId, useState } from 'react'

import type { RemainingRequests } from '../../api/reads'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { Button, Checkbox, Fact, FactLine, TextField } from '../../ui'
import { PhoneFilterBar } from './phone-filter-bar'
import { kindChoiceLabel, remainingLabel, requestKindSwitchLabel } from './request-status'
import type { RequestsView } from './use-requests-view'

export type DiscoveryControlsProps = {
  allowed: readonly RemainingRequests[]
  view: RequestsView
}

/** The search over every title there is, submitted rather than read key by key. */
export function RequestSearch({
  className,
  formRef,
  view,
  withButton = false,
}: Readonly<{
  className?: string
  formRef: RefObject<HTMLFormElement | null>
  view: RequestsView
  withButton?: boolean
}>) {
  const t = useTranslate()
  const submitted = view.query
  const [draft, setDraft] = useState(submitted)
  const [drafted, setDrafted] = useState(submitted)
  if (drafted !== submitted) {
    setDrafted(submitted)
    setDraft(submitted)
  }
  return (
    <form
      aria-label={t('requests.search.label')}
      className={className}
      onSubmit={(event) => {
        event.preventDefault()
        const query = draft.trim()
        if (query !== submitted) view.show({ query: query || undefined }, { replace: false })
      }}
      ref={formRef}
      role="search"
    >
      <TextField
        {...(withButton
          ? { action: <Button type="submit">{t('requests.search.submit')}</Button> }
          : {})}
        enterKeyHint="search"
        label={t('requests.search.label')}
        labelHidden
        onChange={(value) => {
          setDraft(value)
          if (value.trim().length === 0 && submitted !== '') view.show({ query: undefined })
        }}
        placeholder={t('requests.search.placeholder')}
        type="search"
        value={draft}
        variant="search"
      />
    </form>
  )
}

/**
 * Multi-select media type filter chips (`All` plus each allowed media type).
 * With fewer than two media types there is nothing to filter.
 */
export function KindFilterChips({
  className,
  isAll,
  kinds,
  labelHidden = false,
  onSelectAll,
  onToggle,
  selected,
}: Readonly<{
  className?: string
  isAll: boolean
  kinds: readonly string[]
  labelHidden?: boolean
  onSelectAll: () => void
  onToggle: (kind: string, checked: boolean) => void
  selected: readonly string[]
}>) {
  const t = useTranslate()
  const labelId = useId()
  if (kinds.length < 2) return null
  return (
    <div
      aria-labelledby={labelId}
      className={['grid content-start gap-1.5', className ?? ''].join(' ').trimEnd()}
      role="group"
    >
      <span className={labelHidden ? 'sr-only' : 'text-label text-fg-secondary'} id={labelId}>
        {t('requests.kind.label')}
      </span>
      <div className="flex flex-wrap items-center gap-1.5">
        <Checkbox
          isReadOnly={isAll}
          isSelected={isAll}
          label={kindChoiceLabel(t, 'all')}
          onChange={(checked) => {
            if (checked) onSelectAll()
          }}
          variant="chip"
        />
        {kinds.map((kind) => (
          <Checkbox
            isSelected={!isAll && selected.includes(kind)}
            key={kind}
            label={requestKindSwitchLabel(t, kind)}
            onChange={(checked) => onToggle(kind, checked)}
            variant="chip"
          />
        ))}
      </div>
    </div>
  )
}

/** Which media types are listed; with one there is nothing to choose. */
export function KindSwitch({
  allowed,
  className,
  variant = 'segmented',
  view,
}: Readonly<DiscoveryControlsProps & { className?: string; variant?: 'segmented' | 'pills' }>) {
  return (
    <KindFilterChips
      {...(className === undefined ? {} : { className })}
      isAll={view.isAll}
      kinds={allowed.map((entry) => entry.kind)}
      labelHidden={variant === 'segmented'}
      onSelectAll={view.selectAllKinds}
      onToggle={view.toggleKind}
      selected={view.kinds}
    />
  )
}

export function HideAvailable({
  variant,
  view,
}: Readonly<{ variant: 'box' | 'chip'; view: RequestsView }>) {
  const t = useTranslate()
  return (
    <Checkbox
      isSelected={view.hideAvailable}
      label={t('requests.feed.hideAvailable')}
      onChange={(hide) =>
        view.show({ hideAvailable: hide ? true : undefined }, { resetScroll: false })
      }
      variant={variant}
    />
  )
}

/** What is left this week: of the one media type listed, or of each selected in short. */
export function WeeklyQuota({
  allowed,
  className,
  kinds,
}: Readonly<{
  allowed: readonly RemainingRequests[]
  className?: string
  kinds: readonly string[]
}>) {
  const t = useTranslate()
  const listed = allowed.filter(
    (entry) => entry.setUp && (kinds.length === 0 || kinds.includes(entry.kind)),
  )
  const limited = listed.filter((entry) => entry.left !== null && entry.weeklyLimit !== null)
  const [only] = listed
  if (only === undefined) return null
  const textClass = `text-body-sm tabular-nums text-fg-muted ${className ?? ''}`.trimEnd()
  if (listed.length === 1 || limited.length === 0) {
    return (
      <p className={textClass} data-testid="requests-quota">
        {remainingLabel(t, only)}
      </p>
    )
  }
  const unlimited = listed
    .filter((entry) => !limited.includes(entry))
    .map((entry) => t('requests.quota.unlimited', { kind: requestKindSwitchLabel(t, entry.kind) }))
  return (
    <div className={textClass} data-testid="requests-quota">
      <span className="sr-only">
        {[...limited.map((entry) => remainingLabel(t, entry)), ...unlimited].join('. ')}
      </span>
      <div aria-hidden="true">
        <FactLine className="text-fg-muted">
          {limited.map((entry, index) => (
            <Fact key={entry.kind}>
              {t('requests.quota.kind', {
                kind: requestKindSwitchLabel(t, entry.kind),
                left: entry.left ?? 0,
                limit: entry.weeklyLimit ?? 0,
              })}
              {index === limited.length - 1 ? ` ${t('requests.quota.week')}` : null}
            </Fact>
          ))}
          {unlimited.map((words) => (
            <Fact key={words}>{words}</Fact>
          ))}
        </FactLine>
      </div>
    </div>
  )
}

/** A phone's search and filters, with the feed tabs stuck right below them. */
export function DiscoveryBar({
  allowed,
  canBrowse = true,
  formRef,
  view,
}: Readonly<
  DiscoveryControlsProps & { canBrowse?: boolean; formRef: RefObject<HTMLFormElement | null> }
>) {
  const { formatList, t } = useI18n()
  const kindLabel =
    allowed.length < 2
      ? undefined
      : view.isAll
        ? kindChoiceLabel(t, 'all')
        : formatList(view.kinds.map((kind) => requestKindSwitchLabel(t, kind)))
  return (
    <PhoneFilterBar
      active={view.hideAvailable ? 1 : 0}
      kind={kindLabel}
      search={
        canBrowse ? (
          <RequestSearch className="min-w-0 flex-1" formRef={formRef} view={view} />
        ) : null
      }
      testId="discovery-bar"
    >
      <KindSwitch allowed={allowed} variant="pills" view={view} />
      <HideAvailable variant="box" view={view} />
    </PhoneFilterBar>
  )
}
