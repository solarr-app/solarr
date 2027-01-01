import { useState } from 'react'

import { requestablePersonImageUrl, requestablePosterUrl } from '../../api/artwork'
import type {
  ExternalLink,
  RequestableCastMember,
  RequestableCrewMember,
  RequestableTitle,
  RequestableTitleExplore,
  RequestCandidate,
} from '../../api/reads'
import type { MessageKey } from '../../i18n/catalog'
import { kindLabel } from '../../i18n/host-words'
import { useI18n } from '../../i18n/i18n-context'
import type { TitleOrigin } from '../../routing/state'
import { Icon, Panel, Poster, RadioGroup } from '../../ui'
import { HorizontalStripPanel } from './horizontal-strip'
import { PersonPortrait } from './person-portrait'
import { Rating, RequestPersonLink, RequestTitleLink } from './request-cells'
import { TitleStateBadge } from './request-status'

export type TitleExploreSectionsProps = {
  explore: RequestableTitleExplore
  title: RequestableTitle
}

const stripCardWidth = 'w-28 sm:w-32 shrink-0 snap-start scroll-mx-3'
const posterStripCardWidth = 'w-32 sm:w-36 shrink-0 snap-start scroll-mx-3'

const linkLabels: Readonly<Record<string, MessageKey>> = {
  audible: 'requests.links.audible',
  imdb: 'requests.links.imdb',
  tmdb: 'requests.links.tmdb',
  tvdb: 'requests.links.tvdb',
  tvmaze: 'requests.links.tvmaze',
  website: 'requests.links.website',
}

/** Validated external reference links with friendly names (no raw provider IDs). */
export function ExternalLinksList({ links }: Readonly<{ links: readonly ExternalLink[] }>) {
  const t = useI18n().t
  if (links.length === 0) return null
  return (
    <ul className="flex list-none flex-wrap gap-x-4 gap-y-1.5 p-0">
      {links.map((link) => {
        const key = linkLabels[link.kind]
        const label = key === undefined ? link.kind : t(key)
        return (
          <li key={link.kind}>
            <a
              className="inline-flex min-h-6 items-center gap-1 text-body font-medium text-accent underline underline-offset-2 hover:text-accent-hover"
              href={link.url}
              rel="noopener noreferrer"
              target="_blank"
            >
              <span>{label}</span>
              <Icon className="size-3.5 shrink-0" name="external-link" />
            </a>
          </li>
        )
      })}
    </ul>
  )
}

/**
 * Exploration shelves rendered below the hero/seasons/edition sections:
 * Cast & Crew, Collection / Book Series, More like this, and Details.
 */
export function TitleExploreSections({ explore, title }: Readonly<TitleExploreSectionsProps>) {
  const origin: TitleOrigin = {
    kind: title.kind,
    namespace: title.namespace,
    title: title.title,
    value: title.value,
  }
  const hasInlineRecordingCredits =
    title.narrators.length > 0 || title.publisher !== null || title.abridged !== null
  const showCastCrew =
    explore.cast.length > 0 || (!hasInlineRecordingCredits && explore.crew.length > 0)

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      {showCastCrew ? (
        <CastAndCrewPanel
          cast={explore.cast}
          crew={hasInlineRecordingCredits ? [] : explore.crew}
          origin={origin}
        />
      ) : null}
      {explore.collection === null || explore.collection.items.length === 0 ? null : (
        <CollectionPanel collection={explore.collection} origin={origin} title={title} />
      )}
      {explore.recommendations.length === 0 && explore.similar.length === 0 ? null : (
        <RelatedTitlesPanel
          origin={origin}
          recommendations={explore.recommendations}
          similar={explore.similar}
        />
      )}
      <TitleDetailsPanel explore={explore} title={title} />
    </div>
  )
}

function CastAndCrewPanel({
  cast,
  crew,
  origin,
}: Readonly<{
  cast: readonly RequestableCastMember[]
  crew: readonly RequestableCrewMember[]
  origin: TitleOrigin
}>) {
  const { t } = useI18n()
  const groupedCrew = groupCrewByRole(crew)
  const crewLine =
    groupedCrew.length === 0 ? null : (
      <div className="mb-3 flex flex-wrap gap-x-5 gap-y-1.5 text-body-sm text-fg-secondary">
        {groupedCrew.map(([role, members]) => (
          <p className="min-w-0" key={role}>
            <span className="text-fg-muted">{role}: </span>
            {members.map((member, index) => (
              <span key={`${member.name}:${index}`}>
                {index > 0 ? ', ' : null}
                {member.namespace !== null && member.value !== null ? (
                  <RequestPersonLink
                    className="font-medium text-fg underline decoration-border-strong underline-offset-2 hover:text-accent hover:decoration-accent"
                    fromTitle={origin}
                    person={{ namespace: member.namespace, value: member.value }}
                  >
                    {member.name}
                  </RequestPersonLink>
                ) : (
                  <span className="font-medium text-fg">{member.name}</span>
                )}
              </span>
            ))}
          </p>
        ))}
      </div>
    )

  if (cast.length === 0) {
    return (
      <Panel isFlat title={t('requests.explore.castAndCrew')}>
        {crewLine}
      </Panel>
    )
  }

  return (
    <HorizontalStripPanel preamble={crewLine} title={t('requests.explore.castAndCrew')}>
      {cast.map((member, index) => (
        <CastCard
          key={`${member.namespace ?? 'plain'}:${member.value ?? member.name}:${index}`}
          member={member}
          origin={origin}
        />
      ))}
    </HorizontalStripPanel>
  )
}

function CastCard({
  member,
  origin,
}: Readonly<{ member: RequestableCastMember; origin: TitleOrigin }>) {
  const { name, namespace, value, character, hasImage } = member
  const src =
    hasImage && namespace !== null && value !== null
      ? requestablePersonImageUrl(namespace, value)
      : null
  const body = (
    <>
      <PersonPortrait className="mb-1.5 w-full" name={name} src={src} />
      <span className="line-clamp-2 text-body-sm font-medium text-fg">{name}</span>
      {character.trim().length === 0 ? null : (
        <span className="line-clamp-2 text-label text-fg-muted">{character}</span>
      )}
    </>
  )
  if (namespace !== null && value !== null) {
    return (
      <RequestPersonLink
        className={`group flex flex-col rounded-md text-start ${stripCardWidth}`}
        fromTitle={origin}
        person={{ namespace, value }}
      >
        {body}
      </RequestPersonLink>
    )
  }
  return <div className={`flex flex-col ${stripCardWidth}`}>{body}</div>
}

function CollectionPanel({
  collection,
  origin,
  title,
}: Readonly<{
  collection: NonNullable<RequestableTitleExplore['collection']>
  origin: TitleOrigin
  title: RequestableTitle
}>) {
  const t = useI18n().t
  return (
    <HorizontalStripPanel
      id="collection"
      preamble={
        collection.overview.trim().length === 0 ? null : (
          <p className="mb-3 max-w-prose text-body-sm text-fg-secondary">{collection.overview}</p>
        )
      }
      title={t('requests.title.collection', { title: collection.title })}
    >
      {collection.items.map((item) => {
        const isCurrent =
          item.kind === title.kind &&
          item.namespace === title.namespace &&
          item.value === title.value
        return (
          <ExploreTitleCard
            candidate={item}
            isCurrent={isCurrent}
            key={`${item.kind}:${item.namespace}:${item.value}`}
            origin={origin}
          />
        )
      })}
    </HorizontalStripPanel>
  )
}

function RelatedTitlesPanel({
  origin,
  recommendations,
  similar,
}: Readonly<{
  origin: TitleOrigin
  recommendations: readonly RequestCandidate[]
  similar: readonly RequestCandidate[]
}>) {
  const t = useI18n().t
  const hasBoth = recommendations.length > 0 && similar.length > 0
  const [source, setSource] = useState<'recommended' | 'similar'>(
    recommendations.length > 0 ? 'recommended' : 'similar',
  )
  const items = hasBoth
    ? source === 'recommended'
      ? recommendations
      : similar
    : recommendations.length > 0
      ? recommendations
      : similar

  return (
    <HorizontalStripPanel
      actions={
        hasBoth ? (
          <RadioGroup
            label={t('requests.explore.relatedSwitch')}
            labelHidden
            onChange={setSource}
            options={[
              { label: t('requests.explore.recommended'), value: 'recommended' },
              { label: t('requests.explore.similar'), value: 'similar' },
            ]}
            value={source}
            variant="pills"
          />
        ) : undefined
      }
      title={t('requests.explore.moreLikeThis')}
    >
      {items.map((item) => (
        <ExploreTitleCard
          candidate={item}
          isCurrent={false}
          key={`${item.kind}:${item.namespace}:${item.value}`}
          origin={origin}
        />
      ))}
    </HorizontalStripPanel>
  )
}

function ExploreTitleCard({
  candidate,
  isCurrent,
  origin,
}: Readonly<{ candidate: RequestCandidate; isCurrent: boolean; origin: TitleOrigin }>) {
  const t = useI18n().t
  const { hasPoster, holding, kind, namespace, rating, requestStatus, title, value, year } =
    candidate
  return (
    <RequestTitleLink
      className={`group flex flex-col gap-0.5 rounded-md text-start ${posterStripCardWidth}`}
      current={isCurrent}
      fromTitle={isCurrent ? undefined : origin}
      title={candidate}
    >
      <span
        className={[
          'relative mb-1.5 block w-full rounded-md transition-[translate,box-shadow] ease-standard',
          'duration-[var(--solarr-duration-fast)] motion-safe:group-hover:-translate-y-0.5',
          'group-hover:shadow-overlay',
          isCurrent ? 'ring-2 ring-accent' : '',
        ]
          .join(' ')
          .trimEnd()}
      >
        <span aria-hidden="true" className="block">
          <Poster
            alt={title}
            aspect={candidate.coverAspect}
            size="fill"
            src={hasPoster ? requestablePosterUrl(kind, namespace, value) : null}
          />
        </span>
        <span className="absolute start-1.5 top-1.5 flex max-w-[calc(100%-0.75rem)] drop-shadow-sm">
          {isCurrent ? (
            <span className="inline-flex items-center rounded-sm bg-accent px-1.5 py-0.5 text-label font-medium text-fg-on-accent">
              {t('requests.explore.viewing')}
            </span>
          ) : (
            <TitleStateBadge holding={holding} requestStatus={requestStatus} />
          )}
        </span>
      </span>
      <span className="line-clamp-2 text-body-sm font-medium text-fg">{title}</span>
      <span className="flex flex-wrap items-baseline justify-between gap-x-1 text-label text-fg-muted">
        <span className="whitespace-nowrap tabular-nums">
          {year === null ? kindLabel(t, kind) : `${year} · ${kindLabel(t, kind)}`}
        </span>
        {rating === null || rating <= 0 ? null : <Rating value={rating} />}
      </span>
    </RequestTitleLink>
  )
}

function TitleDetailsPanel({
  explore,
  title,
}: Readonly<{ explore: RequestableTitleExplore; title: RequestableTitle }>) {
  const { locale, t } = useI18n()
  const originalTitle =
    explore.originalTitle.trim() &&
    explore.originalTitle.trim().toLowerCase() !== title.title.trim().toLowerCase()
      ? explore.originalTitle.trim()
      : null
  const language = displayName(locale, 'language', explore.originalLanguage)
  const country = displayName(locale, 'region', explore.originalCountry)
  const budget =
    explore.budget !== null && explore.budget > 0 ? formatUsd(locale, explore.budget) : null
  const revenue =
    explore.revenue !== null && explore.revenue > 0 ? formatUsd(locale, explore.revenue) : null
  const tagline = explore.tagline.trim() || null

  const rows: readonly (readonly [MessageKey, string | null])[] = [
    ['requests.details.tagline', tagline],
    ['requests.details.originalTitle', originalTitle],
    ['requests.details.language', language],
    ['requests.details.country', country],
    ['requests.details.budget', budget],
    ['requests.details.revenue', revenue],
  ]
  const hasFacts = rows.some(([, value]) => value !== null)
  if (!hasFacts && explore.externalLinks.length === 0) return null

  return (
    <Panel isFlat title={t('requests.details.title')}>
      <dl className="grid grid-cols-1 gap-x-6 gap-y-4 min-[24rem]:grid-cols-2 lg:grid-cols-3">
        {rows.map(([label, value]) =>
          value === null ? null : (
            <div
              className={
                label === 'requests.details.tagline'
                  ? 'min-w-0 sm:col-span-2 lg:col-span-3'
                  : 'min-w-0'
              }
              key={label}
            >
              <dt className="text-body-sm text-fg-muted">{t(label)}</dt>
              <dd
                className={
                  label === 'requests.details.tagline'
                    ? 'text-body italic text-pretty text-fg-secondary'
                    : 'text-body font-medium break-words tabular-nums text-fg'
                }
              >
                {value}
              </dd>
            </div>
          ),
        )}
        {explore.externalLinks.length === 0 ? null : (
          <div className="min-w-0 sm:col-span-2 lg:col-span-3">
            <dt className="mb-1 text-body-sm text-fg-muted">{t('requests.details.links')}</dt>
            <dd className="min-w-0">
              <ExternalLinksList links={explore.externalLinks} />
            </dd>
          </div>
        )}
      </dl>
    </Panel>
  )
}

function groupCrewByRole(
  crew: readonly RequestableCrewMember[],
): readonly (readonly [string, readonly RequestableCrewMember[]])[] {
  const groups = new Map<string, RequestableCrewMember[]>()
  for (const member of crew) {
    const existing = groups.get(member.role)
    if (existing === undefined) groups.set(member.role, [member])
    else existing.push(member)
  }
  return [...groups.entries()]
}

function displayName(locale: string, type: 'language' | 'region', raw: string): string | null {
  const value = raw.trim()
  if (!value) return null
  try {
    const formatter = new Intl.DisplayNames([locale], { type })
    return formatter.of(value) ?? value
  } catch {
    return value
  }
}

function formatUsd(locale: string, amount: number): string {
  try {
    return new Intl.NumberFormat(locale, {
      currency: 'USD',
      maximumFractionDigits: 0,
      style: 'currency',
    }).format(amount)
  } catch {
    return `$${amount.toLocaleString('en-US')}`
  }
}
