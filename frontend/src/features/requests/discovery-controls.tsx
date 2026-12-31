import { type RefObject, useState } from 'react'

import type { RemainingRequests } from '../../api/reads'
import { useTranslate } from '../../i18n/i18n-context'
import { Button, Checkbox, Fact, FactLine, RadioGroup, TextField } from '../../ui'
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

/** Which media type is listed; with one there is nothing to choose. */
export function KindSwitch({
  allowed,
  className,
  variant = 'segmented',
  view,
}: Readonly<DiscoveryControlsProps & { className?: string; variant?: 'segmented' | 'pills' }>) {
  const t = useTranslate()
  if (allowed.length < 2) return null
  return (
    <RadioGroup
      {...(className === undefined ? {} : { className })}
      label={t('requests.kind.label')}
      labelHidden={variant === 'segmented'}
      onChange={(kind) => view.show({ kind: kind === 'all' ? undefined : kind })}
      options={[
        { label: kindChoiceLabel(t, 'all'), value: 'all' },
        ...allowed.map((entry) => ({
          label: requestKindSwitchLabel(t, entry.kind),
          value: entry.kind,
        })),
      ]}
      value={view.kind}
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

/** What is left this week: of the one media type listed, or of each in short. */
export function WeeklyQuota({
  allowed,
  className,
  kind,
}: Readonly<{ allowed: readonly RemainingRequests[]; className?: string; kind: string }>) {
  const t = useTranslate()
  const listed = allowed.filter((entry) => entry.setUp && (kind === 'all' || entry.kind === kind))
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
  formRef,
  view,
}: Readonly<DiscoveryControlsProps & { formRef: RefObject<HTMLFormElement | null> }>) {
  const t = useTranslate()
  return (
    <PhoneFilterBar
      active={view.hideAvailable ? 1 : 0}
      kind={allowed.length < 2 ? undefined : kindChoiceLabel(t, view.kind)}
      search={<RequestSearch className="min-w-0 flex-1" formRef={formRef} view={view} />}
      testId="discovery-bar"
    >
      <KindSwitch allowed={allowed} variant="pills" view={view} />
      <HideAvailable variant="box" view={view} />
    </PhoneFilterBar>
  )
}
