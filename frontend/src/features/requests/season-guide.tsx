import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import { requestablePartItemsQuery } from '../../api/queries'
import type { RequestablePart, RequestablePartItem, RequestableTitle } from '../../api/reads'
import { useI18n, useTranslate } from '../../i18n/i18n-context'
import { Button, Checkbox, EmptyState, Fact, FactLine, Icon, Panel, Tabs } from '../../ui'
import { ReadState } from '../read-state'
import { runtimeLabel } from './request-cells'
import { HoldingMark, loadFailure, RequestStatusLabel, TitleStateBadge } from './request-status'
import type { SeasonChoice } from './use-season-choice'

/**
 * A series season by season: which one is looked at, what it holds, and beside
 * it the box that puts it in the request.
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
  // Opens where there is something to ask for.
  const [viewed, setViewed] = useState((choice.open[0] ?? parts[0])?.key)
  const season = parts.find((part) => part.key === viewed) ?? parts[0]
  if (season === undefined) return null
  const { canChoose, chosen, open, requestedByPart } = choice
  const isAllChosen = chosen.length === open.length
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
      <Tabs
        items={parts.map((part) => ({
          id: part.key,
          label: (
            <>
              {part.label}
              <TitleStateBadge
                holding={part.holding}
                requestStatus={requestedByPart.get(part.key)?.status ?? null}
              />
              {chosen.includes(part) ? (
                <>
                  <Icon className="-me-1 size-4 shrink-0" name="check" />
                  <span className="sr-only">{t('requests.title.included')}</span>
                </>
              ) : null}
            </>
          ),
        }))}
        label={t('requests.title.seasons')}
        onSelect={setViewed}
        selectedId={season.key}
      >
        <Season choice={choice} season={season} title={title} />
      </Tabs>
    </Panel>
  )
}

function Season({
  choice,
  season,
  title,
}: Readonly<{ choice: SeasonChoice; season: RequestablePart; title: RequestableTitle }>) {
  const t = useTranslate()
  const heading = useRef<HTMLHeadingElement>(null)
  const items = useQuery(
    requestablePartItemsQuery(title.kind, title.namespace, title.value, season.key),
  )
  const requested = choice.requestedByPart.get(season.key)
  const isChosen = choice.chosen.includes(season)
  const retry = async () => {
    // The button goes once this answers; the keyboard stays with the season.
    if ((await items.refetch()).isSuccess) heading.current?.focus()
  }
  return (
    <div className="@container grid grid-cols-[minmax(0,1fr)] gap-2">
      <div
        className={[
          'flex min-h-11 flex-wrap items-center justify-between gap-x-4 gap-y-1 rounded-sm border px-3 py-2',
          isChosen ? 'border-accent bg-accent-surface' : 'border-border bg-surface-sunken',
        ].join(' ')}
      >
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          <h3 className="text-title text-fg" ref={heading} tabIndex={-1}>
            {season.label}
          </h3>
          {requested === undefined ? (
            <HoldingMark holding={season.holding} showEpisodeCount />
          ) : (
            <RequestStatusLabel request={requested} />
          )}
        </div>
        {choice.canChoose && choice.open.includes(season) ? (
          <Checkbox
            isSelected={isChosen}
            label={t('requests.title.include', { part: season.label })}
            onChange={(next) => choice.toggle(season.key, next)}
          />
        ) : null}
      </div>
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
