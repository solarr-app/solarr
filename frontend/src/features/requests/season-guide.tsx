import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import { requestablePartItemImageUrl } from '../../api/artwork'
import { requestablePartItemsQuery } from '../../api/queries'
import type { RequestablePart, RequestablePartItem, RequestableTitle } from '../../api/reads'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { Button, Checkbox, EmptyState, Fact, FactLine, Icon, Panel } from '../../ui'
import { ItemStill } from '../item-still'
import { ReadState } from '../read-state'
import { RemoveRequestAction } from './remove-request-action'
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
  onRemoveError,
  onRemoved,
  parts,
  title,
}: Readonly<{
  choice: SeasonChoice
  onRemoveError?: ((message: string) => void) | undefined
  onRemoved?: (() => void) | undefined
  parts: readonly RequestablePart[]
  title: RequestableTitle
}>) {
  const t = useTranslate()
  // Folded: one season's episodes are already several screens on a phone.
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(() => new Set())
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
          <Button
            isDisabled={choice.isRefreshing}
            onPress={isAllChosen ? choice.clear : choice.chooseAll}
          >
            {t(isAllChosen ? 'requests.title.clearSelection' : 'requests.title.selectMissing')}
          </Button>
        ) : null
      }
      isFlat
      title={t('requests.title.seasons')}
    >
      <ul className="-mx-panel list-none divide-y divide-border border-y border-border p-0">
        {parts.map((season) => (
          <SeasonRow
            choice={choice}
            isExpanded={expanded.has(season.key)}
            key={season.key}
            onRemoveError={onRemoveError}
            onRemoved={onRemoved}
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
  onRemoveError,
  onRemoved,
  onToggleExpand,
  season,
  title,
}: Readonly<{
  choice: SeasonChoice
  isExpanded: boolean
  onRemoveError?: ((message: string) => void) | undefined
  onRemoved?: (() => void) | undefined
  onToggleExpand: () => void
  season: RequestablePart
  title: RequestableTitle
}>) {
  const t = useTranslate()
  const heading = useRef<HTMLHeadingElement>(null)
  const requested = choice.requestedByPart.get(season.key)
  const isRefused = choice.refusedParts.has(season.key)
  const isChosen = choice.chosen.includes(season)
  const canSelect = choice.canChoose && choice.open.includes(season)

  return (
    <li
      className={[
        'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
        isChosen ? 'bg-accent-surface/50' : '',
      ].join(' ')}
    >
      <div className="flex min-h-12 flex-wrap items-center justify-between gap-x-3 gap-y-1 px-panel py-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1">
          {canSelect ? (
            <Checkbox
              isDisabled={choice.isRefreshing}
              isSelected={isChosen}
              label={t('requests.title.include', { part: season.label })}
              labelHidden
              onChange={(next) => choice.toggle(season.key, next)}
            />
          ) : null}
          <h3 className="text-body font-semibold text-fg outline-none" ref={heading} tabIndex={-1}>
            {season.label}
          </h3>
          {requested !== undefined ? (
            <RequestStatusLabel request={requested} />
          ) : isRefused ? (
            <span className="text-body-sm text-fg-muted">{t('requests.operator.partRefused')}</span>
          ) : (
            <HoldingMark holding={season.holding} showEpisodeCount />
          )}
        </div>
        <div className="flex items-center gap-1">
          {requested === undefined ? null : (
            <RemoveRequestAction
              onError={onRemoveError}
              onRemoved={onRemoved}
              request={requested}
              shape="icon"
            />
          )}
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
    <div className="@container border-t border-border">
      <ReadState
        data={items.data}
        describe={(error) => loadFailure(t, error)}
        error={items.error}
        isPending={items.isPending}
        onRetry={() => void retry()}
        pending="rows"
        subject={t('requests.guide.pending')}
      >
        {(episodes) => {
          const withImage = episodes.some((one) => one.hasImage)
          return episodes.length === 0 ? (
            <EmptyState title={t('requests.guide.empty')} />
          ) : (
            <ol className="list-none p-0">
              {episodes.map((episode, index) => (
                // A season can list one number twice; its order is fixed.
                <Episode
                  episode={episode}
                  imageUrl={
                    episode.hasImage
                      ? requestablePartItemImageUrl(title, season.key, episode.code)
                      : null
                  }
                  key={`${episode.code}:${index}`}
                  withImage={withImage}
                />
              ))}
            </ol>
          )
        }}
      </ReadState>
    </div>
  )
}

function Episode({
  episode,
  imageUrl,
  withImage,
}: Readonly<{
  episode: RequestablePartItem
  imageUrl: string | null
  /** Whether the season has images, so that every row keeps the room for one. */
  withImage: boolean
}>) {
  const { formatDateTime, t } = useI18n()
  const { airDate, code, number, overview, runtimeMinutes, title } = episode
  const runtime = runtimeLabel(t, runtimeMinutes)
  return (
    <li
      className={[
        'grid items-start gap-x-3 gap-y-1.5 border-b border-border/60 px-panel py-3 last:border-b-0',
        withImage
          ? 'grid-cols-[7rem_minmax(0,1fr)] @2xl:grid-cols-[10rem_minmax(0,1fr)] @2xl:grid-rows-[auto_1fr]'
          : 'grid-cols-[minmax(0,1fr)]',
      ].join(' ')}
    >
      {withImage ? <ItemStill className="w-full @2xl:row-span-2" src={imageUrl} /> : null}
      <div className="grid min-w-0 gap-0.5">
        <h4 className="text-body font-semibold text-fg">
          <span className="me-2 font-mono text-body-sm font-normal text-fg-muted">{code}</span>{' '}
          <span>{title.trim() || t('requests.guide.untitled', { number })}</span>
        </h4>
        {airDate === null && runtime === null ? null : (
          <FactLine className="tabular-nums text-fg-muted">
            {airDate === null ? null : (
              <Fact>
                {formatDateTime(new Date(`${airDate}T00:00:00`), { dateStyle: 'medium' })}
              </Fact>
            )}
            {runtime === null ? null : <Fact>{runtime}</Fact>}
          </FactLine>
        )}
      </div>
      {overview.trim().length === 0 ? null : (
        // Under the image on a phone, where beside it there is room for a few words a line.
        <p
          className={[
            'max-w-prose text-body text-pretty text-fg-secondary',
            withImage ? 'col-span-2 @2xl:col-span-1 @2xl:col-start-2' : '',
          ]
            .join(' ')
            .trimEnd()}
        >
          {overview}
        </p>
      )}
    </li>
  )
}
