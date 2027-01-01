import { type ReactNode, useId, useState } from 'react'

import { requestableBackdropUrl, requestablePosterUrl } from '../../api/artwork'
import type { OperatorTarget, RequestableTitle } from '../../api/reads'
import { kindLabel } from '../../i18n/host-words'
import { useI18n } from '../../i18n/i18n-context'
import type { TitleOrigin } from '../../routing/state'
import { Button, Fact, FactLine, Icon, Poster } from '../../ui'
import { Rating, RequestPersonLink, runtimeLabel } from './request-cells'
import { OperatorTargetStatusBadge, rollUpRequests, TitleStateBadge } from './request-status'
import { hasEdition } from './title-details'

export type PersonLinkTarget = Readonly<{ namespace: string; value: string }>

/**
 * What a title is, under its own wide art. The words stand below the art, on
 * the page's own surface, so any picture leaves them readable; only the poster
 * reaches up into it.
 */
export function TitleStage({
  action,
  authorLinks,
  collectionHref,
  onWatchTrailer,
  operatorTarget,
  title,
}: Readonly<{
  /** The request, or what became of it. */
  action: ReactNode
  authorLinks?: ReadonlyMap<string, PersonLinkTarget> | undefined
  collectionHref?: string | undefined
  onWatchTrailer: () => void
  operatorTarget?: OperatorTarget | null | undefined
  title: RequestableTitle
}>) {
  const { formatList, t } = useI18n()
  const headingId = useId()
  const { kind, namespace, value } = title
  const origin: TitleOrigin = { kind, namespace, title: title.title, value }
  const src = title.hasBackdrop ? requestableBackdropUrl(kind, namespace, value) : null
  // The year is not said twice where the title already ends with it.
  const year = title.year === null || title.title.endsWith(`(${title.year})`) ? null : title.year
  // With the details of a recording, its series is among them.
  const collection = hasEdition(title) ? null : title.collectionTitle
  const overview = title.overview.trim()
  return (
    <section
      aria-labelledby={headingId}
      className="@container min-w-0 overflow-hidden rounded-lg border border-border bg-surface-raised shadow-raised max-md:-mx-panel max-md:rounded-none max-md:border-0 max-md:bg-transparent max-md:shadow-none"
    >
      <div className="relative">
        <Backdrop src={src} />
        {title.trailerId === null ? null : (
          <Button className="absolute end-3 top-3 @2xl:end-4 @2xl:top-4" onPress={onWatchTrailer}>
            <Icon className="size-4" filled name="play" />
            {t('requests.inspect.trailer')}
          </Button>
        )}
      </div>
      <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-4 px-4 pb-5 max-md:px-panel @2xl:grid-cols-[auto_minmax(0,1fr)_12rem] @5xl:grid-cols-[auto_minmax(0,1fr)_14rem] @2xl:grid-rows-[auto_1fr] @2xl:gap-x-6 @2xl:gap-y-3 @2xl:px-6 @2xl:pb-6">
        <div className="relative -mt-14 w-24 @2xl:row-span-2 @2xl:-mt-24 @2xl:w-40">
          <Poster
            alt={title.title}
            aspect={title.coverAspect}
            className="shadow-overlay"
            size="fill"
            src={title.hasPoster ? requestablePosterUrl(kind, namespace, value) : null}
          />
        </div>
        <div className="grid min-w-0 content-start gap-1.5 pt-2 @2xl:pt-3">
          <h1 className="text-heading break-words text-fg @2xl:text-display" id={headingId}>
            {title.title}{' '}
            {year === null ? null : (
              <span className="font-normal tabular-nums text-fg-muted">({year})</span>
            )}
          </h1>
          {title.authors.length === 0 ? null : (
            <p className="text-body text-fg">
              {authorLinks === undefined || authorLinks.size === 0
                ? t('requests.title.by', { names: formatList(title.authors) })
                : `${t('requests.title.byLabel')} `}
              {authorLinks === undefined || authorLinks.size === 0
                ? null
                : title.authors.map((name, index) => {
                    const person = authorLinks.get(name)
                    return (
                      <span key={`${name}:${index}`}>
                        {index > 0 ? ', ' : null}
                        {person === undefined ? (
                          name
                        ) : (
                          <RequestPersonLink
                            className="font-medium text-accent underline decoration-border-strong underline-offset-2 hover:decoration-accent"
                            fromTitle={origin}
                            person={person}
                          >
                            {name}
                          </RequestPersonLink>
                        )}
                      </span>
                    )
                  })}
            </p>
          )}
          {operatorTarget !== undefined && operatorTarget !== null ? (
            <OperatorTargetStatusBadge
              soFar={operatorTarget.soFar}
              status={operatorTarget.status}
            />
          ) : title.parts === null ? null : (
            <TitleStateBadge
              holding={title.holding}
              requestStatus={rollUpRequests(title.requests)}
            />
          )}
        </div>
        <div className="col-span-2 grid content-start gap-2 empty:hidden @2xl:col-span-1 @2xl:col-start-3 @2xl:row-start-1 @2xl:pt-3 @5xl:row-span-2 @5xl:row-start-1">
          {action}
        </div>
        <div className="col-span-2 grid content-start gap-3 @2xl:col-start-2 @2xl:row-start-2 @5xl:col-span-1 @5xl:col-start-2">
          <StageFacts title={title} />
          {title.genres.length === 0 && collection === null ? null : (
            <FactLine className="text-body-sm text-fg-muted">
              {title.genres.length === 0 ? null : <Fact>{title.genres.join(', ')}</Fact>}
              {collection === null ? null : (
                <Fact className="text-accent">
                  {collectionHref === undefined ? (
                    t('requests.title.collection', { title: collection })
                  ) : (
                    <a
                      className="underline underline-offset-2 hover:text-accent-hover"
                      href={collectionHref}
                    >
                      {t('requests.title.collection', { title: collection })}
                    </a>
                  )}
                </Fact>
              )}
            </FactLine>
          )}
          {overview.length === 0 ? null : (
            <p className="max-w-prose text-body text-pretty text-fg-secondary">{overview}</p>
          )}
        </div>
      </div>
    </section>
  )
}

function StageFacts({ title }: Readonly<{ title: RequestableTitle }>) {
  const { formatNumber, t } = useI18n()
  const { rating, ratingVotes } = title
  // A recording's length is among its details.
  const runtime = hasEdition(title) ? null : runtimeLabel(t, title.runtimeMinutes)
  const makers = new Set([title.network, title.studio])
  return (
    <FactLine className="text-body tabular-nums">
      <Fact>{kindLabel(t, title.kind)}</Fact>
      {title.certification === null ? null : <Fact>{title.certification}</Fact>}
      {runtime === null ? null : <Fact>{runtime}</Fact>}
      {rating === null || rating <= 0 ? null : (
        <Fact>
          <span className="font-semibold text-fg">
            <Rating value={rating} />
          </span>
          {ratingVotes === null || ratingVotes <= 0 ? null : (
            <span className="text-fg-muted">
              <span aria-hidden="true"> ({formatNumber(ratingVotes)})</span>{' '}
              <span className="sr-only">{t('requests.title.votes', { count: ratingVotes })}</span>
            </span>
          )}
        </Fact>
      )}
      {title.status === null ? null : <Fact>{title.status}</Fact>}
      {[...makers].map((maker) => (maker === null ? null : <Fact key={maker}>{maker}</Fact>))}
    </FactLine>
  )
}

/**
 * Wide art fading into the surface below it. A title known to have none gets a
 * lower band in the accent; art that fails leaves that colour at the height the
 * picture had, so nothing moves.
 */
function Backdrop({ src }: Readonly<{ src: string | null }>) {
  const [failed, setFailed] = useState(false)
  return (
    <div
      className={[
        'relative overflow-hidden bg-linear-to-b from-accent-surface to-surface-raised',
        src === null ? 'h-24 @2xl:h-32' : 'h-40 @2xl:h-60 @5xl:h-72',
      ].join(' ')}
    >
      {src === null || failed ? null : (
        <>
          <img
            alt=""
            className="size-full object-cover object-[50%_25%]"
            decoding="async"
            onError={() => setFailed(true)}
            src={src}
          />
          <div className="absolute inset-0 bg-linear-to-b from-transparent from-35% to-surface-raised" />
        </>
      )}
    </div>
  )
}
