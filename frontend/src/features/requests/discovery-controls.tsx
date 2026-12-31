import { type RefObject, useId, useState } from 'react'

import type { RemainingRequests } from '../../api/reads'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { Button, Checkbox, Fact, FactLine, OptionsPopover, TextField } from '../../ui'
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
  onClear,
  view,
  withButton = false,
}: Readonly<{
  className?: string
  formRef: RefObject<HTMLFormElement | null>
  onClear?: () => void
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
  const handleClear = () => {
    setDraft('')
    if (submitted !== '') view.show({ query: undefined }, { replace: false })
    onClear?.()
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
        clearLabel={t('requests.search.clear')}
        enterKeyHint="search"
        label={t('requests.search.label')}
        labelHidden
        onChange={(value) => {
          setDraft(value)
          if (value.trim().length === 0 && submitted !== '') view.show({ query: undefined })
        }}
        onClear={handleClear}
        placeholder={t('requests.search.placeholder')}
        type="search"
        value={draft}
        variant="search"
      />
    </form>
  )
}

/**
 * Multi-select media type filter: a compact filter popover on desktop, or a
 * vertical checkbox list inside the phone filter sheet. With fewer than two
 * media types there is nothing to filter.
 */
export function KindFilter({
  isAll,
  kinds,
  onSelectAll,
  onToggle,
  selected,
  variant = 'popover',
}: Readonly<{
  isAll: boolean
  kinds: readonly string[]
  onSelectAll: () => void
  onToggle: (kind: string, checked: boolean) => void
  selected: readonly string[]
  variant?: 'popover' | 'list'
}>) {
  const { formatList, t } = useI18n()
  const labelId = useId()
  if (kinds.length < 2) return null

  const checkboxes = (
    <div className="grid gap-1.5">
      {kinds.map((kind) => (
        <Checkbox
          isSelected={!isAll && selected.includes(kind)}
          key={kind}
          label={requestKindSwitchLabel(t, kind)}
          onChange={(checked) => onToggle(kind, checked)}
          variant="box"
        />
      ))}
    </div>
  )

  if (variant === 'list') {
    return (
      <div aria-labelledby={labelId} className="grid content-start gap-2" role="group">
        <div className="flex items-center justify-between gap-2">
          <span className="text-label text-fg-secondary" id={labelId}>
            {t('requests.kind.label')}
          </span>
          {isAll ? null : (
            <Button onPress={onSelectAll} variant="ghost">
              {kindChoiceLabel(t, 'all')}
            </Button>
          )}
        </div>
        {checkboxes}
      </div>
    )
  }

  const summary = isAll
    ? kindChoiceLabel(t, 'all')
    : formatList(selected.map((kind) => requestKindSwitchLabel(t, kind)))

  return (
    <OptionsPopover
      align="start"
      ariaLabel={`${t('requests.kind.label')}: ${summary}`}
      data-testid="requests-kind-filter"
      filter={{ isActive: !isAll }}
      label={summary}
      popoverClassName="w-52 max-w-[calc(100vw-2rem)]"
      title={t('requests.kind.label')}
      titleHidden
    >
      {checkboxes}
      <div className="border-t border-border pt-2.5">
        <Button isDisabled={isAll} onPress={onSelectAll} variant="secondary">
          {kindChoiceLabel(t, 'all')}
        </Button>
      </div>
    </OptionsPopover>
  )
}

/** Which media types are listed; with one there is nothing to choose. */
export function KindSwitch({
  allowed,
  variant = 'popover',
  view,
}: Readonly<DiscoveryControlsProps & { variant?: 'popover' | 'list' }>) {
  return (
    <KindFilter
      isAll={view.isAll}
      kinds={allowed.map((entry) => entry.kind)}
      onSelectAll={view.selectAllKinds}
      onToggle={view.toggleKind}
      selected={view.kinds}
      variant={variant}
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
  onClearSearch,
  view,
}: Readonly<
  DiscoveryControlsProps & {
    canBrowse?: boolean
    formRef: RefObject<HTMLFormElement | null>
    onClearSearch?: () => void
  }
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
          <RequestSearch
            className="min-w-0 flex-1"
            formRef={formRef}
            {...(onClearSearch === undefined ? {} : { onClear: onClearSearch })}
            view={view}
          />
        ) : null
      }
      testId="discovery-bar"
    >
      <KindSwitch allowed={allowed} variant="list" view={view} />
      <div className="border-t border-border pt-3">
        <HideAvailable variant="box" view={view} />
      </div>
    </PhoneFilterBar>
  )
}
