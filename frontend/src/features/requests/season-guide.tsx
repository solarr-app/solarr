import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import { requestablePartItemsQuery } from '../../api/queries'
import type { RequestablePart, RequestablePartItem, RequestableTitle } from '../../api/reads'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { Button, Checkbox, EmptyState, Fact, FactLine, Icon, Panel } from '../../ui'
import { ReadState } from '../read-state'
import { runtimeLabel } from './request-cells'
import { HoldingMark, loadFailure, RequestStatusLabel } from './request-status'
import type { SeasonChoice } from './use-season-choice'

/**
 * A series season by season, Seerr-style: every season sits in one compact
 * checklist so picking several seasons takes seconds, and any season expands
 * inline to show its episodes and descriptions.
 */
export function SeasonGuide({
  choice,
  parts,
  title,
}: Readonly<{
  choice: SeasonChoice
  parts: readonly RequestablePart[]
  title: RequestableTitle
}>) {
  const t = useTranslate()
  // Open the first requestable season (or first season) so episodes are in view.
  const initial = (choice.open[0] ?? parts[0])?.key
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(
    () => new Set(initial === undefined ? [] : [initial]),
  )
  if (parts.length === 0) return null
  const { canChoose, chosen, open } = choice
  const isAllChosen = chosen.length === open.length

  const toggleExpanded = (key: string) => {
    setExpanded((current) => {
      const next = new Set(current)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  return (
    <Panel
      actions={
        canChoose && open.length > 1 ? (
          <Button onPress={isAllChosen ? choice.clear : choice.chooseAll}>
            {t(isAllChosen ? 'requests.title.clearSelection' : 'requests.title.selectMissing')}
          </Button>
        ) : null
      }
      title={t('requests.title.seasons')}
    >
      <ul className="grid list-none gap-2 p-0">
        {parts.map((season) => (
          <SeasonRow
            choice={choice}
            isExpanded={expanded.has(season.key)}
            key={season.key}
            onToggleExpand={() => toggleExpanded(season.key)}
            season={season}
            title={title}
          />
        ))}
      </ul>
    </Panel>
  )
}

function SeasonRow({
  choice,
  isExpanded,
  onToggleExpand,
  season,
  title,
}: Readonly<{
  choice: SeasonChoice
  isExpanded: boolean
  onToggleExpand: () => void
  season: RequestablePart
  title: RequestableTitle
}>) {
  const t = useTranslate()
  const heading = useRef<HTMLHeadingElement>(null)
  const requested = choice.requestedByPart.get(season.key)
  const isChosen = choice.chosen.includes(season)
  const canSelect = choice.canChoose && choice.open.includes(season)

  return (
    <li
      className={[
        'overflow-hidden rounded-sm border transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
        isChosen ? 'border-accent bg-accent-surface/50' : 'border-border bg-surface-raised',
      ].join(' ')}
    >
      <div className="flex min-h-12 flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 py-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1">
          {canSelect ? (
            <Checkbox
              isSelected={isChosen}
              label={t('requests.title.include', { part: season.label })}
              labelHidden
              onChange={(next) => choice.toggle(season.key, next)}
            />
          ) : null}
          <h3 className="text-body font-semibold text-fg outline-none" ref={heading} tabIndex={-1}>
            {season.label}
          </h3>
          {requested === undefined ? (
            <HoldingMark holding={season.holding} showEpisodeCount />
          ) : (
            <RequestStatusLabel request={requested} />
          )}
        </div>
        <button
          aria-expanded={isExpanded}
          aria-label={t(
            isExpanded ? 'requests.guide.hideEpisodes' : 'requests.guide.showEpisodes',
            {
              part: season.label,
            },
          )}
          className="inline-flex min-h-8 cursor-pointer items-center gap-1 rounded-sm px-2 text-body-sm text-fg-secondary hover:bg-surface-sunken hover:text-fg"
          onClick={onToggleExpand}
          type="button"
        >
          <span>{t('requests.guide.episodes')}</span>
          <Icon
            className={`size-4 transition-transform duration-[var(--solarr-duration-fast)] ${
              isExpanded ? 'rotate-90' : ''
            }`.trimEnd()}
            name="chevron"
          />
        </button>
      </div>
      {isExpanded ? <SeasonEpisodes heading={heading} season={season} title={title} /> : null}
    </li>
  )
}

function SeasonEpisodes({
  heading,
  season,
  title,
}: Readonly<{
  heading: React.RefObject<HTMLHeadingElement | null>
  season: RequestablePart
  title: RequestableTitle
}>) {
  const t = useTranslate()
  const items = useQuery(
    requestablePartItemsQuery(title.kind, title.namespace, title.value, season.key),
  )
  const retry = async () => {
    if ((await items.refetch()).isSuccess) heading.current?.focus()
  }
  return (
    <div className="@container border-t border-border bg-surface-sunken/40">
      <ReadState
        data={items.data}
        describe={(error) => loadFailure(t, error)}
        error={items.error}
        isPending={items.isPending}
        onRetry={() => void retry()}
        pending="rows"
        subject={t('requests.guide.pending')}
      >
        {(episodes) =>
          episodes.length === 0 ? (
            <EmptyState title={t('requests.guide.empty')} />
          ) : (
            <ol className="list-none p-0">
              {episodes.map((episode, index) => (
                // A season can list one number twice; its order is fixed.
                <Episode episode={episode} key={`${episode.code}:${index}`} />
              ))}
            </ol>
          )
        }
      </ReadState>
    </div>
  )
}

function Episode({ episode }: Readonly<{ episode: RequestablePartItem }>) {
  const { formatDateTime, t } = useI18n()
  const { airDate, code, number, overview, runtimeMinutes, title } = episode
  const runtime = runtimeLabel(t, runtimeMinutes)
  return (
    <li className="grid grid-cols-[minmax(4rem,auto)_minmax(0,1fr)] gap-x-3 gap-y-0.5 border-b border-border px-3 py-3 last:border-b-0 @2xl:grid-cols-[minmax(4rem,auto)_minmax(0,1fr)_auto]">
      <span className="row-span-3 pt-px font-mono text-body-sm text-fg-muted @2xl:row-span-2">
        {code}
      </span>
      <h4 className="text-body font-semibold text-fg">
        {title.trim() || t('requests.guide.untitled', { number })}
      </h4>
      {airDate === null && runtime === null ? null : (
        <FactLine className="tabular-nums text-fg-muted">
          {airDate === null ? null : (
            <Fact>{formatDateTime(new Date(`${airDate}T00:00:00`), { dateStyle: 'medium' })}</Fact>
          )}
          {runtime === null ? null : <Fact>{runtime}</Fact>}
        </FactLine>
      )}
      {overview.trim().length === 0 ? null : (
        <p className="col-start-2 mt-0.5 max-w-prose text-body text-pretty text-fg-secondary">
          {overview}
        </p>
      )}
    </li>
  )
}
