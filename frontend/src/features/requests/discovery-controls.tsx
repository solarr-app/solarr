import { type RefObject, useState } from 'react'

import type { RemainingRequests } from '../../api/reads'
import { useTranslate } from '../../i18n/i18n-context'
import {
  BottomSheet,
  Button,
  Checkbox,
  Fact,
  FactLine,
  Icon,
  RadioGroup,
  TextField,
} from '../../ui'
import { remainingLabel, requestKindSwitchLabel } from './request-status'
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
        { label: t('requests.kind.all'), value: 'all' },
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

/**
 * A phone's search and filters, at the foot of the screen where a thumb is. The
 * page leaves room below its content for it.
 */
export function DiscoveryDock({
  allowed,
  formRef,
  view,
}: Readonly<DiscoveryControlsProps & { formRef: RefObject<HTMLFormElement | null> }>) {
  const t = useTranslate()
  const [isOpen, setIsOpen] = useState(false)
  const active = (view.kind !== 'all' && allowed.length > 1 ? 1 : 0) + (view.hideAvailable ? 1 : 0)
  return (
    <>
      <div className="pointer-events-none fixed inset-x-0 bottom-0 z-20 bg-linear-to-t from-surface from-30% to-transparent px-3 pt-6 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        <div
          className="pointer-events-auto mx-auto flex max-w-md items-center gap-2 rounded-lg border border-border-strong bg-surface-overlay p-2 shadow-overlay"
          data-testid="discovery-dock"
        >
          <RequestSearch className="min-w-0 flex-1" formRef={formRef} view={view} />
          <Button className="shrink-0" onPress={() => setIsOpen(true)}>
            <Icon className="size-4" name="filter" />
            {t('requests.filters.title')}
            {active === 0 ? null : (
              <>
                {' '}
                <span className="flex size-5 items-center justify-center rounded-full bg-accent text-label tabular-nums text-fg-on-accent">
                  {active}
                </span>{' '}
                <span className="sr-only">{t('requests.filters.active')}</span>
              </>
            )}
          </Button>
        </div>
      </div>
      <BottomSheet isOpen={isOpen} onOpenChange={setIsOpen} title={t('requests.filters.title')}>
        <div className="grid gap-4">
          <KindSwitch allowed={allowed} variant="pills" view={view} />
          <HideAvailable variant="box" view={view} />
          <Button className="w-full" onPress={() => setIsOpen(false)} variant="primary">
            {t('requests.filters.done')}
          </Button>
        </div>
      </BottomSheet>
    </>
  )
}
