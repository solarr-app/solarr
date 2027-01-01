import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { requestableBackdropUrl, requestablePosterUrl } from '../../api/artwork'
import { discoverRequestableQuery } from '../../api/queries'
import type { RequestCandidate } from '../../api/reads'
import { kindLabel } from '../../i18n/host-words'
import { useTranslate } from '../../i18n/i18n-context'
import { Button, Fact, FactLine, Icon, Poster } from '../../ui'
import { isAvailable } from './candidate-grid'
import { Rating } from './request-cells'
import { TitleStateBadge } from './request-status'
import { candidateKey } from './use-discovery-feed'

const SPOTLIGHT_TITLES = 5

// One height for every title and for the wait, so the feed below stays put.
const frameClass = 'min-h-58 rounded-lg border border-border bg-surface-raised'

/**
 * A few trending titles, one at a time, turned by hand. Everything shown comes
 * with the feed: no title is looked up until it is opened.
 */
export function DiscoverySpotlight({
  hideAvailable,
  kinds,
  onSelect,
  scope,
}: Readonly<{
  hideAvailable: boolean
  kinds: readonly string[]
  onSelect: (candidate: RequestCandidate, anchor?: HTMLElement | null) => void
  scope?: string
}>) {
  const t = useTranslate()
  const { data, isPending } = useQuery(discoverRequestableQuery(kinds, 'trending', 1, scope))
  const [chosen, setChosen] = useState(0)

  if (isPending) return <div aria-hidden="true" className={frameClass} />
  const offered = (data?.items ?? []).filter((item) => !(hideAvailable && isAvailable(item)))
  const titles = [
    ...offered.filter((item) => item.hasBackdrop),
    ...offered.filter((item) => !item.hasBackdrop),
  ].slice(0, SPOTLIGHT_TITLES)
  const index = Math.min(chosen, titles.length - 1)
  const candidate = titles[index]
  if (candidate === undefined) return null
  const { hasBackdrop, hasPoster, holding, namespace, overview, rating, requestStatus } = candidate
  const { title, value, year } = candidate
  const turn = (by: number) => setChosen((index + by + titles.length) % titles.length)

  return (
    <section
      aria-label={t('requests.spotlight.title')}
      className={`${frameClass} relative isolate grid overflow-hidden`}
    >
      <SpotlightArt
        key={candidateKey(candidate)}
        src={hasBackdrop ? requestableBackdropUrl(candidate.kind, namespace, value) : null}
      />
      <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-4 p-4 @2xl:gap-5 @2xl:p-5">
        <span aria-hidden="true" className="w-20 self-center @2xl:w-32">
          <Poster
            alt={title}
            aspect={candidate.coverAspect}
            className="shadow-overlay"
            size="fill"
            src={hasPoster ? requestablePosterUrl(candidate.kind, namespace, value) : null}
          />
        </span>
        <div className="flex min-w-0 flex-col gap-3">
          <div aria-live="polite" className="grid gap-1.5 @2xl:max-w-[34rem]">
            <TitleStateBadge holding={holding} requestStatus={requestStatus} />
            <h2 className="line-clamp-2 text-heading text-fg">
              {title}{' '}
              {year === null ? null : (
                <span className="font-normal tabular-nums text-fg-muted">{year}</span>
              )}
            </h2>
            <FactLine className="tabular-nums">
              <Fact>{kindLabel(t, candidate.kind)}</Fact>
              {rating === null || rating <= 0 ? null : (
                <Fact>
                  <Rating value={rating} />
                </Fact>
              )}
            </FactLine>
            {overview.length === 0 ? null : (
              <p className="line-clamp-2 text-body text-fg">{overview}</p>
            )}
          </div>
          <div className="mt-auto flex flex-wrap items-center justify-between gap-2">
            <Button
              onPress={(event) =>
                onSelect(candidate, event.target instanceof HTMLElement ? event.target : null)
              }
              variant="primary"
            >
              {t('requests.spotlight.details')}
            </Button>
            {titles.length < 2 ? null : (
              <SpotlightTurner index={index} onChoose={setChosen} onTurn={turn} titles={titles} />
            )}
          </div>
        </div>
      </div>
    </section>
  )
}

// Where the row is too narrow for both, the dots alone turn it.
const turnClass =
  'hidden size-8 cursor-pointer items-center justify-center rounded-full text-fg-secondary hover:bg-surface-sunken hover:text-fg @2xl:flex'

function SpotlightTurner({
  index,
  onChoose,
  onTurn,
  titles,
}: Readonly<{
  index: number
  onChoose: (index: number) => void
  onTurn: (by: number) => void
  titles: readonly RequestCandidate[]
}>) {
  const t = useTranslate()
  return (
    <div className="flex items-center rounded-full border border-border bg-surface-raised p-0.5">
      <button
        aria-label={t('requests.spotlight.previous')}
        className={turnClass}
        onClick={() => onTurn(-1)}
        type="button"
      >
        <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
      </button>
      {titles.map((one, position) => (
        <button
          aria-current={position === index ? 'true' : undefined}
          aria-label={t('requests.spotlight.show', { title: one.title })}
          className="group flex size-6 cursor-pointer items-center justify-center rounded-full"
          key={candidateKey(one)}
          onClick={() => onChoose(position)}
          type="button"
        >
          <span
            className={[
              'h-2 rounded-full transition-[width,background-color] ease-standard',
              'duration-[var(--solarr-duration-fast)]',
              position === index
                ? 'w-4 bg-accent'
                : 'w-2 bg-border-control group-hover:bg-fg-secondary',
            ].join(' ')}
          />
        </button>
      ))}
      <button
        aria-label={t('requests.spotlight.next')}
        className={turnClass}
        onClick={() => onTurn(1)}
        type="button"
      >
        <Icon className="size-4 rtl:rotate-180" name="chevron" />
      </button>
    </div>
  )
}

/** Wide art behind the words, faded out where they are read. */
function SpotlightArt({ src }: Readonly<{ src: string | null }>) {
  const [failed, setFailed] = useState(false)
  if (src === null || failed) return null
  return (
    <div
      aria-hidden="true"
      className="absolute inset-y-0 end-0 -z-10 w-full @2xl:w-3/4"
      data-spotlight-art=""
    >
      <img
        alt=""
        className="size-full object-cover object-[50%_25%]"
        decoding="async"
        onError={() => setFailed(true)}
        src={src}
      />
      {/* Solid under the words, whatever the art; the rest shows it. */}
      <div
        className={[
          'absolute inset-0 bg-surface-raised/88',
          '@2xl:bg-transparent @2xl:bg-linear-to-r @2xl:rtl:bg-linear-to-l',
          '@2xl:from-surface-raised @2xl:from-10% @2xl:to-surface-raised/60',
          '@5xl:via-surface-raised/85 @5xl:via-50% @5xl:to-surface-raised/15 @5xl:to-95%',
        ].join(' ')}
      />
    </div>
  )
}
