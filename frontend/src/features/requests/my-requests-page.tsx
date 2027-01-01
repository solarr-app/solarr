import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import {
  discoverRequestableQuery,
  remainingRequestsQuery,
  searchRequestableQuery,
} from '../../api/queries'
import type { DiscoveryFeed, RemainingRequests, RequestCandidate } from '../../api/reads'
import { narrowDataQuery, useMediaQuery, wideLayoutQuery } from '../../design/use-media-query'
import { useTranslate } from '../../i18n/i18n-context'
import { discoveryFeeds } from '../../routing/state'
import { useStatePageTitle } from '../../shell/page-title'
import { usePermission } from '../../shell/permissions'
import { Button, EmptyState, ErrorState, Panel, PendingSkeleton, RadioGroup } from '../../ui'
import { ReadState } from '../read-state'
import { AllRequests } from './all-requests-page'
import { CandidateGrid, type CandidateChoice, isAvailable, posterGridClass } from './candidate-grid'
import {
  DiscoveryBar,
  HideAvailable,
  KindTabs,
  RequestSearch,
  WeeklyQuota,
} from './discovery-controls'
import { DiscoveryFeedList, feedLabelKeys } from './discovery-feed'
import { DiscoverySpotlight } from './discovery-spotlight'
import { MyRequests } from './my-requests-panel'
import { belowBarsClass } from './phone-filter-bar'
import { QuickInspect } from './quick-inspect'
import { loadFailure, notSetUpMessage } from './request-status'
import { SwipePager } from './swipe-pager'
import { TrailerModal } from './trailer-modal'
import { candidateKey } from './use-discovery-feed'
import { type RequestsView, useRequestsView } from './use-requests-view'

/**
 * A Requester's start page: titles to browse or search in the active media
 * type, what is left this week, and their own requests.
 */
export function MyRequestsPage() {
  const t = useTranslate()
  useStatePageTitle(null, { inPage: true })
  const remaining = useQuery(remainingRequestsQuery())
  const allowed = remaining.data
  const isDiscovering = allowed === undefined ? remaining.isPending : allowed.length > 0

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <h1 className="sr-only">{t('page.requests.title')}</h1>
      <ReadState
        data={allowed}
        describe={(error) => loadFailure(t, error)}
        error={remaining.error}
        isPending={remaining.isPending}
        onRetry={() => void remaining.refetch()}
        pending="posters"
        subject={t('requests.feed.pending')}
      >
        {(kinds) =>
          kinds.length > 0 ? (
            <Discovery allowed={kinds} />
          ) : (
            <p className="text-body text-fg-secondary" role="status">
              {t('requests.noneAllowed')}
            </p>
          )
        }
      </ReadState>
      {/* With nothing to browse, the reader's own requests are the page. */}
      {isDiscovering ? null : <WholeList />}
    </div>
  )
}

function WholeList() {
  const t = useTranslate()
  const isAdminView = usePermission('requests.view')
  return isAdminView ? (
    <Panel title={t('requests.all.title')}>
      <AllRequests />
    </Panel>
  ) : (
    <Panel title={t('requests.list.title')}>
      <MyRequests />
    </Panel>
  )
}

function Discovery({ allowed }: Readonly<{ allowed: readonly RemainingRequests[] }>) {
  const t = useTranslate()
  const isAdminView = usePermission('requests.view')
  const view = useRequestsView(allowed)
  const isNarrow = useMediaQuery(narrowDataQuery)
  const isWide = useMediaQuery(wideLayoutQuery)
  const page = useRef<HTMLDivElement>(null)
  const searchForm = useRef<HTMLFormElement>(null)

  // What is inspected belongs to the list it was picked from.
  const kindsKey = view.scopeKey || view.apiKinds.join(',')
  const list = [kindsKey, view.feed, view.query].join('\n')
  const [picked, setPicked] = useState<Readonly<{
    anchor: HTMLElement | null
    candidate: RequestCandidate
    list: string
  }> | null>(null)
  if (
    picked !== null &&
    (picked.list !== list || (view.hideAvailable && isAvailable(picked.candidate)))
  ) {
    setPicked(null)
  }
  const inspected = picked?.candidate ?? null
  const [trailer, setTrailer] = useState<string | null>(null)

  const activeEntry = allowed.find((entry) => entry.kind === view.kind)
  const canBrowse = activeEntry?.setUp === true
  const isSearching = view.query !== ''
  const onDiscoverTab = view.tab === 'discover'

  // Shares cache with DiscoveryFeedList so search-only kinds hide feed pills without extra requests.
  const firstPage = useQuery({
    ...discoverRequestableQuery(view.apiKinds, view.feed, 1, kindsKey),
    enabled: onDiscoverTab && canBrowse && !isSearching,
  }).data
  const isSearchOnly =
    firstPage !== undefined &&
    firstPage.items.length === 0 &&
    firstPage.unsupportedKinds.length > 0 &&
    firstPage.unavailableKinds.length === 0

  const choice: CandidateChoice = {
    onSelect: (candidate, anchor) => {
      const nextKey = candidateKey(candidate)
      if (inspected !== null && candidateKey(inspected) === nextKey) {
        setPicked(null)
        return
      }
      const resolvedAnchor =
        anchor ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null)
      setPicked({ anchor: resolvedAnchor, candidate, list })
    },
    selectedKey: inspected === null ? null : candidateKey(inspected),
  }
  const closeInspector = () => {
    setPicked(null)
  }
  const clearSearch = () => {
    // On a phone, focusing the search field after clearing would bring the keyboard up over the feed.
    if (isNarrow) {
      requestAnimationFrame(() => {
        const target =
          page.current?.querySelector<HTMLElement>(
            `[role="tablist"][aria-label="${t('requests.feed.label')}"] [role="tab"][aria-selected="true"]`,
          ) ??
          page.current?.querySelector<HTMLElement>(
            `[role="tablist"][aria-label="${t('requests.kind.label')}"] [role="tab"][aria-selected="true"]`,
          )
        target?.focus()
      })
      return
    }
    searchForm.current?.querySelector('input')?.focus()
  }

  const listed = isSearching ? (
    <SearchResults {...choice} view={view} />
  ) : isSearchOnly ? (
    <Feed {...choice} feed={view.feed} view={view} />
  ) : isNarrow ? (
    <SwipePager
      label={t('requests.feed.label')}
      onChange={(feed) => showFeed(view, feed)}
      options={discoveryFeeds.map((feed) => ({ label: t(feedLabelKeys[feed]), value: feed }))}
      renderPane={(feed) => <Feed {...choice} feed={feed} view={view} />}
      value={view.feed}
    />
  ) : (
    <Feed {...choice} feed={view.feed} view={view} />
  )

  const browseOrFallback = canBrowse ? (
    <div className={`@container min-w-0 ${isNarrow ? belowBarsClass : ''}`.trimEnd()}>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
        {isSearching || isNarrow || isSearchOnly ? null : (
          <>
            <DiscoverySpotlight
              activeFeed={view.feed}
              from={view.asked}
              hideAvailable={view.hideAvailable}
              key={kindsKey}
              kinds={view.apiKinds}
              scope={kindsKey}
            />
            <FilterRow view={view} />
          </>
        )}
        {listed}
      </div>
      {inspected === null ? null : (
        <QuickInspect
          anchor={picked?.anchor ?? null}
          candidate={inspected}
          from={view.asked}
          mode={isWide ? 'drawer' : 'sheet'}
          onClose={closeInspector}
          onWatchTrailer={setTrailer}
        />
      )}
    </div>
  ) : (
    <>
      <p className="text-body text-fg-secondary" role="status">
        {notSetUpMessage(t, view.kind)}
      </p>
      <WholeList />
    </>
  )

  const discoverContent = isNarrow ? (
    // Not a grid on a phone, where its search sticks to the top of all of this.
    <div className="flex flex-col gap-2">
      <WeeklyQuota entry={activeEntry} />
      <KindTabs allowed={allowed} isNarrow view={view}>
        {canBrowse ? (
          <DiscoveryBar
            canBrowse={canBrowse}
            formRef={searchForm}
            onClearSearch={clearSearch}
            view={view}
          />
        ) : null}
        {browseOrFallback}
      </KindTabs>
    </div>
  ) : (
    <KindTabs allowed={allowed} quota={<WeeklyQuota entry={activeEntry} />} view={view}>
      {canBrowse ? (
        <RequestSearch
          className="min-w-48 flex-1"
          formRef={searchForm}
          onClear={clearSearch}
          view={view}
          withButton
        />
      ) : null}
      {browseOrFallback}
    </KindTabs>
  )

  const requestsContent = isAdminView ? <AllRequests /> : <MyRequests />

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4" ref={page}>
      {onDiscoverTab ? discoverContent : requestsContent}
      <TrailerModal
        isOpen={trailer !== null}
        onClose={() => setTrailer(null)}
        title={inspected?.title ?? ''}
        trailerId={trailer ?? ''}
      />
    </div>
  )
}

function showFeed(view: RequestsView, feed: DiscoveryFeed) {
  // The default is left out of the address, and the reader stays where they are.
  view.show({ feed: feed === 'trending' ? undefined : feed }, { resetScroll: false })
}

function Feed({
  feed,
  view,
  ...choice
}: Readonly<CandidateChoice & { feed: DiscoveryFeed; view: RequestsView }>) {
  const scope = view.scopeKey || view.apiKinds.join(',')
  return (
    <DiscoveryFeedList
      {...choice}
      feed={feed}
      hideAvailable={view.hideAvailable}
      key={`${scope}:${feed}`}
      kinds={view.apiKinds}
      onShowAvailable={() => view.show({ hideAvailable: undefined }, { resetScroll: false })}
      scope={scope}
    />
  )
}

function FilterRow({ view }: Readonly<{ view: RequestsView }>) {
  const t = useTranslate()
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
      <RadioGroup
        label={t('requests.feed.label')}
        labelHidden
        onChange={(feed) => showFeed(view, feed)}
        options={discoveryFeeds.map((feed) => ({ label: t(feedLabelKeys[feed]), value: feed }))}
        value={view.feed}
        variant="pills"
      />
      <HideAvailable variant="chip" view={view} />
    </div>
  )
}

/** The titles a search found, in the place of the feed. */
function SearchResults({ view, ...choice }: Readonly<CandidateChoice & { view: RequestsView }>) {
  const t = useTranslate()
  const isNarrow = useMediaQuery(narrowDataQuery)
  const scope = view.scopeKey || view.apiKinds.join(',')
  const search = useQuery(searchRequestableQuery(view.apiKinds, view.query, scope))
  const shown = view.hideAvailable
    ? search.data?.filter((candidate) => !isAvailable(candidate))
    : search.data
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <p aria-live="polite" className="text-body-sm tabular-nums text-fg-muted">
          {shown === undefined ? null : t('requests.search.count', { count: shown.length })}
        </p>
        {isNarrow ? null : <HideAvailable variant="chip" view={view} />}
      </div>
      {search.data === undefined || shown === undefined ? (
        search.error === null ? (
          <PendingSkeleton
            gridClassName={posterGridClass}
            shape="posters"
            subject={t('requests.search.pending')}
          />
        ) : (
          <ErrorState
            description={loadFailure(t, search.error)}
            onRetry={() => void search.refetch()}
          />
        )
      ) : shown.length > 0 ? (
        <CandidateGrid {...choice} candidates={shown} testId="request-search-results" />
      ) : search.data.length > 0 ? (
        <EmptyState
          action={
            <Button onPress={() => view.show({ hideAvailable: undefined }, { resetScroll: false })}>
              {t('requests.feed.showAvailable')}
            </Button>
          }
          title={t('requests.search.allHidden')}
        />
      ) : (
        <EmptyState title={t('requests.search.empty', { term: view.query })} />
      )}
    </div>
  )
}
