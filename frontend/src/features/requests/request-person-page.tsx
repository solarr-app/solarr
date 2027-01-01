import { useQuery } from '@tanstack/react-query'
import { Link, useLocation } from '@tanstack/react-router'
import { useId, useMemo, useState } from 'react'

import { requestablePersonImageUrl, requestablePosterUrl } from '../../api/artwork'
import { requestablePersonQuery } from '../../api/queries'
import type { RequestablePerson, RequestablePersonCredit } from '../../api/reads'
import { kindLabel } from '../../i18n/host-words'
import { useI18n } from '../../i18n/i18n-context'
import { PageHeader, useStatePageTitle } from '../../shell/page-title'
import { usePermission } from '../../shell/permissions'
import { popDetailState, type PersonOrigin } from '../../routing/state'
import {
  Button,
  Checkbox,
  EmptyState,
  Fact,
  FactLine,
  Icon,
  Poster,
  RadioGroup,
  Select,
} from '../../ui'
import { ReadState } from '../read-state'
import { isAvailable, posterGridClass } from './candidate-grid'
import { PersonPortrait } from './person-portrait'
import { Rating, RequestPersonLink, RequestTitleLink } from './request-cells'
import { isNotFound, kindChoiceLabel, titleLoadFailure, TitleStateBadge } from './request-status'
import { ExternalLinksList } from './title-explore'

export type RequestPersonPageProps = {
  namespace: string
  value: string
}

type SortKey = 'popular' | 'newest' | 'rating'

type MergedCredit = {
  title: RequestablePersonCredit['title']
  roles: readonly string[]
  popularity: number
}

/** One person's portrait, bio, external links, and filterable allowed credits. */
export function RequestPersonPage({ namespace, value }: Readonly<RequestPersonPageProps>) {
  const t = useI18n().t
  const personQuery = useQuery(requestablePersonQuery(namespace, value))
  const data = personQuery.data
  useStatePageTitle(data?.name ?? null, { inPage: true })
  const origin = useLocation({ select: (location) => location.state.origin })
  const cameFrom = useLocation({ select: (location) => location.state.requests })
  const fromTitle = useLocation({ select: (location) => location.state.fromTitle })
  const fromPerson = useLocation({ select: (location) => location.state.fromPerson })
  const parentChain = useLocation({ select: (location) => location.state.parentChain })
  const backState = popDetailState({ origin, parentChain, requests: cameFrom })
  const discoverBackSearch = origin?.to === '/discover' ? origin.search : cameFrom
  const canOwnRequests = usePermission('requests.own')

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {fromTitle !== undefined ? (
          <RequestTitleLink
            backState={backState ?? null}
            className="-ms-1 inline-flex min-h-6 items-center gap-1 text-body-sm text-accent underline"
            title={fromTitle}
          >
            <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
            {t('requests.backTo', { name: fromTitle.title })}
          </RequestTitleLink>
        ) : fromPerson !== undefined ? (
          <RequestPersonLink
            backState={backState ?? null}
            className="-ms-1 inline-flex min-h-6 items-center gap-1 text-body-sm text-accent underline"
            person={fromPerson}
          >
            <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
            {t('requests.backTo', { name: fromPerson.name })}
          </RequestPersonLink>
        ) : origin?.to === '/requests' ? (
          <Link
            className="-ms-1 inline-flex min-h-6 items-center gap-1 text-body-sm text-accent underline"
            search={origin.search ?? {}}
            to="/requests"
          >
            <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
            {t('requests.backTo', {
              name: t(canOwnRequests ? 'requests.list.title' : 'requests.all.title'),
            })}
          </Link>
        ) : (
          <Link
            className="-ms-1 inline-flex min-h-6 items-center gap-1 text-body-sm text-accent underline"
            search={discoverBackSearch ?? {}}
            to="/discover"
          >
            <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
            {t(discoverBackSearch?.query ? 'requests.title.backToResults' : 'requests.title.back')}
          </Link>
        )}
      </div>
      {data === undefined ? <PageHeader title={t('page.request.person')} /> : null}
      <ReadState
        data={data}
        describe={(error) => titleLoadFailure(t, error)}
        error={personQuery.error}
        isPending={personQuery.isPending}
        onRetry={isNotFound(personQuery.error) ? undefined : () => void personQuery.refetch()}
        pending="header"
        subject={t('requests.person.pending')}
      >
        {(person) => <PersonDetail key={`${person.namespace}:${person.value}`} person={person} />}
      </ReadState>
    </div>
  )
}

function PersonDetail({ person }: Readonly<{ person: RequestablePerson }>) {
  const { formatDateTime, t } = useI18n()
  const headingId = useId()
  const [bioExpanded, setBioExpanded] = useState(false)
  const bio = person.biography.trim()
  const isLongBio = bio.length > 280

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
      <section
        aria-labelledby={headingId}
        className="min-w-0 rounded-lg border border-border bg-surface-raised p-4 shadow-raised max-md:-mx-panel max-md:rounded-none max-md:border-x-0 max-md:border-t-0 max-md:bg-transparent max-md:px-panel max-md:shadow-none sm:p-6"
      >
        <div
          className={
            person.hasImage
              ? 'grid grid-cols-[6rem_minmax(0,1fr)] gap-4 sm:grid-cols-[10rem_minmax(0,1fr)] sm:gap-6'
              : 'grid grid-cols-[minmax(0,1fr)] gap-3'
          }
        >
          {person.hasImage ? (
            <PersonPortrait
              className="w-full"
              name={person.name}
              src={requestablePersonImageUrl(person.namespace, person.value)}
            />
          ) : null}
          <div className="grid min-w-0 content-start gap-2.5">
            <h1 className="text-heading break-words text-fg sm:text-display" id={headingId}>
              {person.name}
            </h1>
            <FactLine className="text-body-sm tabular-nums text-fg-muted">
              {person.knownFor.trim() ? <Fact>{person.knownFor}</Fact> : null}
              {person.birthday === null ? null : (
                <Fact>
                  {t('requests.person.born', {
                    date: formatDateTime(new Date(`${person.birthday}T00:00:00`), {
                      dateStyle: 'medium',
                    }),
                  })}
                </Fact>
              )}
              {person.deathday === null ? null : (
                <Fact>
                  {t('requests.person.died', {
                    date: formatDateTime(new Date(`${person.deathday}T00:00:00`), {
                      dateStyle: 'medium',
                    }),
                  })}
                </Fact>
              )}
              {person.placeOfBirth.trim() ? <Fact>{person.placeOfBirth}</Fact> : null}
            </FactLine>
            <ExternalLinksList links={person.externalLinks} />
            {bio.length === 0 ? null : (
              <div className="grid justify-items-start gap-1.5">
                <p
                  className={[
                    'max-w-prose text-body whitespace-pre-line text-pretty text-fg-secondary',
                    isLongBio && !bioExpanded ? 'line-clamp-4' : '',
                  ]
                    .join(' ')
                    .trimEnd()}
                >
                  {bio}
                </p>
                {isLongBio ? (
                  <Button onPress={() => setBioExpanded((open) => !open)}>
                    {t(bioExpanded ? 'requests.person.hideBio' : 'requests.person.showBio')}
                  </Button>
                ) : null}
              </div>
            )}
          </div>
        </div>
      </section>

      <PersonCredits person={person} />
    </div>
  )
}

function PersonCredits({ person }: Readonly<{ person: RequestablePerson }>) {
  const t = useI18n().t
  const kinds = useMemo(
    () => [...new Set(person.credits.map((credit) => credit.title.kind))],
    [person.credits],
  )
  const departments = useMemo(
    () => new Set(person.credits.map((credit) => credit.department)),
    [person.credits],
  )
  const hasBothDepartments = departments.has('cast') && departments.has('crew')

  const [kindFilter, setKindFilter] = useState<string>('all')
  const [department, setDepartment] = useState<'all' | 'cast' | 'crew'>('all')
  const [sort, setSort] = useState<SortKey>('popular')
  const [hideAvailable, setHideAvailable] = useState(false)

  const origin: PersonOrigin = {
    name: person.name,
    namespace: person.namespace,
    value: person.value,
  }

  const displayed = useMemo<readonly MergedCredit[]>(() => {
    const filtered = person.credits.filter((credit) => {
      if (kindFilter !== 'all' && credit.title.kind !== kindFilter) return false
      if (department !== 'all' && credit.department !== department) return false
      if (hideAvailable && isAvailable(credit.title)) return false
      return true
    })
    const grouped = new Map<
      string,
      { title: RequestablePersonCredit['title']; roles: string[]; popularity: number }
    >()
    for (const credit of filtered) {
      const key = `${credit.title.kind}:${credit.title.namespace}:${credit.title.value}`
      const role = credit.role.trim()
      const pop = credit.popularity ?? 0
      const existing = grouped.get(key)
      if (existing === undefined) {
        grouped.set(key, {
          popularity: pop,
          roles: role ? [role] : [],
          title: credit.title,
        })
      } else {
        if (role && !existing.roles.includes(role)) existing.roles.push(role)
        if (pop > existing.popularity) existing.popularity = pop
      }
    }
    const items = [...grouped.values()]
    items.sort((left, right) => {
      if (sort === 'newest') return (right.title.year ?? 0) - (left.title.year ?? 0)
      if (sort === 'rating') return (right.title.rating ?? 0) - (left.title.rating ?? 0)
      return right.popularity - left.popularity
    })
    return items
  }, [department, hideAvailable, kindFilter, person.credits, sort])

  return (
    <section aria-labelledby="person-credits-heading" className="@container grid min-w-0 gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-heading text-fg" id="person-credits-heading">
          {t('requests.person.credits', { count: displayed.length })}
        </h2>
      </div>

      {person.credits.length === 0 ? null : (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3">
            {kinds.length > 1 ? (
              <RadioGroup
                label={t('requests.kind.label')}
                labelHidden
                onChange={setKindFilter}
                options={[
                  { label: kindChoiceLabel(t, 'all'), value: 'all' },
                  ...kinds.map((kind) => ({ label: kindLabel(t, kind), value: kind })),
                ]}
                value={kindFilter}
                variant="segmented"
              />
            ) : null}
            {hasBothDepartments ? (
              <RadioGroup
                label={t('requests.person.department')}
                labelHidden
                onChange={setDepartment}
                options={[
                  { label: kindChoiceLabel(t, 'all'), value: 'all' },
                  { label: t('requests.person.cast'), value: 'cast' },
                  { label: t('requests.person.crew'), value: 'crew' },
                ]}
                value={department}
                variant="pills"
              />
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Select<SortKey>
              label={t('requests.person.sort')}
              labelHidden
              onChange={setSort}
              options={[
                { id: 'popular', label: t('requests.person.sort.popular') },
                { id: 'newest', label: t('requests.person.sort.newest') },
                { id: 'rating', label: t('requests.person.sort.rating') },
              ]}
              value={sort}
            />
            <Checkbox
              isSelected={hideAvailable}
              label={t('requests.feed.hideAvailable')}
              onChange={setHideAvailable}
              variant="chip"
            />
          </div>
        </div>
      )}

      {displayed.length === 0 ? (
        <EmptyState title={t('requests.person.noCredits')} />
      ) : (
        <ul className={posterGridClass} data-testid="person-credits-grid">
          {displayed.map(({ roles, title }) => (
            <li className="min-w-0" key={`${title.kind}:${title.namespace}:${title.value}`}>
              <RequestTitleLink
                className="group flex w-full min-w-0 flex-col gap-0.5 rounded-md text-start"
                fromPerson={origin}
                title={title}
              >
                <span className="relative mb-1.5 block w-full rounded-md transition-[translate,box-shadow] ease-standard duration-[var(--solarr-duration-fast)] motion-safe:group-hover:-translate-y-0.5 group-hover:shadow-overlay">
                  <span aria-hidden="true" className="block">
                    <Poster
                      alt={title.title}
                      aspect={title.coverAspect}
                      size="fill"
                      src={
                        title.hasPoster
                          ? requestablePosterUrl(title.kind, title.namespace, title.value)
                          : null
                      }
                    />
                  </span>
                  <span className="absolute start-1.5 top-1.5 flex max-w-[calc(100%-0.75rem)] drop-shadow-sm">
                    <TitleStateBadge holding={title.holding} requestStatus={title.requestStatus} />
                  </span>
                </span>
                <span className="line-clamp-2 text-body font-medium text-fg">{title.title}</span>
                {roles.length === 0 ? null : (
                  <span className="line-clamp-1 text-body-sm text-fg-secondary">
                    {roles.join(' · ')}
                  </span>
                )}
                <span className="flex flex-wrap items-baseline justify-between gap-x-1 text-body-sm text-fg-muted">
                  <span className="whitespace-nowrap tabular-nums">
                    {title.year === null
                      ? kindLabel(t, title.kind)
                      : `${title.year} · ${kindLabel(t, title.kind)}`}
                  </span>
                  {title.rating === null || title.rating <= 0 ? null : (
                    <Rating value={title.rating} />
                  )}
                </span>
              </RequestTitleLink>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
