import { type ReactNode, type RefObject, useState } from 'react'
import { Tab, TabList, TabPanel, Tabs as AriaTabs } from 'react-aria-components'

import type { RemainingRequests } from '../../api/reads'
import { useTranslate } from '../../i18n/i18n-context'
import { Button, Checkbox, Icon, type IconName, TextField } from '../../ui'
import { stickyPageBarClass, useStickyPageBarHeight } from './phone-filter-bar'
import {
  remainingLabel,
  requestKindSearchPlaceholder,
  requestKindSwitchLabel,
} from './request-status'
import type { RequestsView } from './use-requests-view'

function kindIcon(kind: string): IconName | null {
  if (kind === 'movie') return 'movie'
  if (kind === 'series') return 'tv'
  if (kind === 'audiobook') return 'audiobook'
  return null
}

/** The search over the active media type, submitted rather than read key by key. */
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
        placeholder={requestKindSearchPlaceholder(t, view.kind)}
        type="search"
        value={draft}
        variant="search"
      />
    </form>
  )
}

const sectionTabClass = [
  '-mb-px flex shrink-0 cursor-pointer items-center gap-2 border-b-2 border-transparent px-3 py-2',
  'text-body-sm whitespace-nowrap text-fg-secondary outline-none',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'data-hovered:border-border-strong data-hovered:text-fg',
  'data-selected:border-accent data-selected:font-semibold data-selected:text-accent',
  'data-focus-visible:rounded-t-sm data-focus-visible:ring-2 data-focus-visible:ring-focus data-focus-visible:ring-inset',
].join(' ')

/**
 * Full-width underline section tabs for choosing the single active media type
 * on Discover (Option A). Wraps the Discover content inside React Aria's
 * `TabPanel` so `aria-controls` always references a valid panel. With fewer
 * than two allowed media types, the tab bar is omitted and `children` render
 * directly.
 */
export function KindTabs({
  allowed,
  children,
  isNarrow = false,
  quota,
  view,
}: Readonly<{
  allowed: readonly RemainingRequests[]
  children: ReactNode
  isNarrow?: boolean
  quota?: ReactNode
  view: RequestsView
}>) {
  const t = useTranslate()
  const stackClass = isNarrow ? 'flex flex-col gap-2' : 'grid grid-cols-[minmax(0,1fr)] gap-4'
  if (allowed.length < 2) {
    return (
      <div className={stackClass}>
        {quota}
        {children}
      </div>
    )
  }

  return (
    <AriaTabs
      // The tab or control in focus has a ring of its own.
      className={`${stackClass} outline-none`}
      keyboardActivation="manual"
      onSelectionChange={(id) => view.selectKind(String(id))}
      selectedKey={view.kind}
    >
      <div className="flex min-w-0 items-center justify-between gap-3 border-b border-border">
        <TabList
          aria-label={t('requests.kind.label')}
          className={
            isNarrow
              ? 'relative flex min-w-0 flex-1 overflow-x-auto overscroll-x-contain [scrollbar-width:thin]'
              : 'relative flex min-w-0 items-center gap-1 overflow-x-auto overscroll-x-contain [scrollbar-width:thin]'
          }
        >
          {allowed.map((entry) => {
            const icon = kindIcon(entry.kind)
            return (
              <Tab
                className={`${sectionTabClass} ${isNarrow ? 'flex-1 justify-center px-2' : ''}`.trimEnd()}
                id={entry.kind}
                key={entry.kind}
              >
                {icon === null ? null : <Icon className="size-4 shrink-0" name={icon} />}
                <span>{requestKindSwitchLabel(t, entry.kind)}</span>
              </Tab>
            )
          })}
        </TabList>
        {quota === undefined || quota === null ? null : <div className="shrink-0">{quota}</div>}
      </div>
      <TabPanel
        className={
          isNarrow
            ? 'flex min-w-0 flex-col gap-2 outline-none'
            : 'grid min-w-0 grid-cols-[minmax(0,1fr)] gap-3 outline-none'
        }
        id={view.kind}
        key={view.kind}
      >
        {children}
      </TabPanel>
    </AriaTabs>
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

/** What is left this week for the single active media type. */
export function WeeklyQuota({
  className,
  entry,
}: Readonly<{
  className?: string
  entry: RemainingRequests | undefined
}>) {
  const t = useTranslate()
  if (entry === undefined || !entry.setUp) return null
  const textClass = `text-body-sm tabular-nums text-fg-muted ${className ?? ''}`.trimEnd()
  return (
    <p className={textClass} data-testid="requests-quota">
      {remainingLabel(t, entry)}
    </p>
  )
}

/** A phone's sticky search row with a direct Hide available toggle (no filter sheet). */
export function DiscoveryBar({
  canBrowse = true,
  formRef,
  onClearSearch,
  view,
}: Readonly<{
  canBrowse?: boolean
  formRef: RefObject<HTMLFormElement | null>
  onClearSearch?: () => void
  view: RequestsView
}>) {
  const t = useTranslate()
  useStickyPageBarHeight()
  if (!canBrowse) return null
  return (
    <div className={stickyPageBarClass} data-testid="discovery-bar">
      <RequestSearch
        className="min-w-0 flex-1"
        formRef={formRef}
        {...(onClearSearch === undefined ? {} : { onClear: onClearSearch })}
        view={view}
      />
      <Button
        aria-label={t('requests.feed.hideAvailable')}
        className="shrink-0"
        isSelected={view.hideAvailable}
        onPress={() =>
          view.show(
            { hideAvailable: view.hideAvailable ? undefined : true },
            { resetScroll: false },
          )
        }
        variant="secondary"
      >
        {view.hideAvailable ? <Icon className="size-4 shrink-0" name="check" /> : null}
        <span>{t('requests.feed.hideAvailable')}</span>
      </Button>
    </div>
  )
}
