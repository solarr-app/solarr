import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'

import { myRequestsQuery, remainingRequestsQuery, searchRequestableQuery } from '../../api/queries'
import type { DiscoveryFeed, RemainingRequests, RequestCandidate } from '../../api/reads'
import {
  narrowDataQuery,
  useMediaQuery,
  wideDataQuery,
  wideLayoutQuery,
} from '../../design/use-media-query'
import { useTranslate } from '../../i18n/i18n-context'
import { discoveryFeeds } from '../../routing/state'
import { pageScrollSelector } from '../../shell/app-shell'
import { useStatePageTitle } from '../../shell/page-title'
import {
  BottomSheet,
  Button,
  EmptyState,
  ErrorState,
  Icon,
  Panel,
  PendingSkeleton,
  RadioGroup,
} from '../../ui'
import { ReadState } from '../read-state'
import { CandidateGrid, type CandidateChoice, isAvailable, posterGridClass } from './candidate-grid'
import {
  DiscoveryDock,
  HideAvailable,
  KindSwitch,
  RequestSearch,
  WeeklyQuota,
} from './discovery-controls'
import { DiscoveryFeedList, feedLabelKeys } from './discovery-feed'
import { DiscoverySpotlight } from './discovery-spotlight'
import { MobileFeedPager } from './mobile-feed-pager'
import { MyRequests } from './my-requests-panel'
import { QuickInspect } from './quick-inspect'
import { loadFailure, notSetUpMessage } from './request-status'
import { TrailerModal } from './trailer-modal'
import { candidateKey } from './use-discovery-feed'
import { type RequestsView, useRequestsView } from './use-requests-view'

/**
 * A Requester's start page: titles to browse or search among the media types
 * they may request, what is left this week, and their own requests.
 */
export function MyRequestsPage() {
  const t = useTranslate()
  const remaining = useQuery(remainingRequestsQuery())
  const allowed = remaining.data
  const isDiscovering = allowed === undefined ? remaining.isPending : allowed.length > 0
  // The page draws its own heading, in one line with the search where it fits.
  useStatePageTitle(isDiscovering ? t('requests.discover.title') : null, { inPage: isDiscovering })

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      {allowed === undefined && isDiscovering ? <DiscoverHeading /> : null}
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

function DiscoverHeading({ className }: Readonly<{ className?: string }>) {
  const t = useTranslate()
  return (
    <h1
      className={`min-w-0 text-heading text-fg outline-none ${className ?? ''}`.trimEnd()}
      tabIndex={-1}
    >
      {t('requests.discover.title')}
    </h1>
  )
}

function WholeList() {
  const t = useTranslate()
  return (
    <Panel title={t('requests.list.title')}>
      <MyRequests isWhole />
    </Panel>
  )
}

function Discovery({ allowed }: Readonly<{ allowed: readonly RemainingRequests[] }>) {
  const t = useTranslate()
  const view = useRequestsView(allowed)
  const isNarrow = useMediaQuery(narrowDataQuery)
  const isWide = useMediaQuery(wideLayoutQuery)
  // Beside the sidebar there is room for the heading, the search and the rest in one line.
  const isOneLine = !useMediaQuery(wideDataQuery)
  const mine = useQuery(myRequestsQuery())
  const mineId = useId()
  const [isMineOpen, setIsMineOpen] = useState(false)
  const page = useRef<HTMLDivElement>(null)
  const searchForm = useRef<HTMLFormElement>(null)
  const { hold } = useHeldPlace()

  // What is inspected belongs to the list it was picked from.
  const list = [view.kind, view.feed, view.query].join('\n')
  const [picked, setPicked] = useState<Readonly<{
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

  const current = allowed.find((entry) => entry.kind === view.kind)
  const canBrowse = current?.setUp ?? allowed.some((entry) => entry.setUp)
  const isSearching = view.query !== ''
  useDockRoom(isNarrow && canBrowse)

  const choice: CandidateChoice = {
    onSelect: (candidate) => {
      hold(document.activeElement)
      setPicked({ candidate, list })
    },
    selectedKey: inspected === null ? null : candidateKey(inspected),
  }
  const closeInspector = () => {
    hold(page.current?.querySelector('[aria-pressed="true"]') ?? null)
    setPicked(null)
  }
  const backToDiscovery = () => {
    view.show({ query: undefined }, { replace: false })
    // The button goes with the results. The search field is where it led from,
    // but on a phone that would bring the keyboard up over the feed.
    const back = isNarrow
      ? page.current?.querySelector('h1')
      : searchForm.current?.querySelector('input')
    back?.focus()
  }

  const listed = isSearching ? (
    <SearchResults
      {...choice}
      filters={
        isNarrow ? null : <FilterTail allowed={isOneLine ? allowed : undefined} view={view} />
      }
      onBack={backToDiscovery}
      view={view}
    />
  ) : isNarrow ? (
    <MobileFeedPager
      activeFeed={view.feed}
      feeds={discoveryFeeds.map((feed) => ({ feed, label: t(feedLabelKeys[feed]) }))}
      onChangeFeed={(feed) => showFeed(view, feed)}
      renderPane={(feed, isNear) => (isNear ? <Feed {...choice} feed={feed} view={view} /> : null)}
    />
  ) : (
    <Feed {...choice} feed={view.feed} view={view} />
  )

  const mineButton = (
    <Button
      {...(isNarrow ? {} : { 'aria-controls': mineId, 'aria-expanded': isMineOpen })}
      className="shrink-0"
      onPress={() => setIsMineOpen(!isMineOpen)}
    >
      {mine.data === undefined
        ? t('requests.list.title')
        : t('requests.mine.button', { count: mine.data.length })}
    </Button>
  )

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4" ref={page}>
      {isNarrow ? (
        <div className="grid gap-1">
          <div className="flex items-center justify-between gap-3">
            <DiscoverHeading />
            {canBrowse ? mineButton : null}
          </div>
          <WeeklyQuota allowed={allowed} kind={view.kind} />
          {/* Without the dock, which is where a phone chooses it otherwise. */}
          {canBrowse ? null : (
            <KindSwitch allowed={allowed} className="mt-2" variant="pills" view={view} />
          )}
        </div>
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
          {isOneLine ? null : (
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <DiscoverHeading />
              <WeeklyQuota allowed={allowed} kind={view.kind} />
            </div>
          )}
          <div className="flex flex-wrap items-center gap-3">
            {isOneLine ? <DiscoverHeading className="me-2" /> : null}
            {canBrowse ? (
              <RequestSearch
                className="min-w-48 flex-1"
                formRef={searchForm}
                view={view}
                withButton
              />
            ) : null}
            <KindSwitch allowed={allowed} view={view} />
            {canBrowse ? mineButton : null}
          </div>
        </div>
      )}

      {isNarrow ? (
        <BottomSheet
          isOpen={isMineOpen && canBrowse}
          onOpenChange={setIsMineOpen}
          title={t('requests.list.title')}
        >
          <div className="grid gap-4">
            <MyRequests />
          </div>
        </BottomSheet>
      ) : (
        <div className="empty:hidden" id={mineId}>
          {isMineOpen && canBrowse ? (
            <Panel title={t('requests.list.title')}>
              <MyRequests />
            </Panel>
          ) : null}
        </div>
      )}

      {canBrowse ? (
        <div className="flex min-w-0 items-start gap-5">
          <div className={`@container min-w-0 flex-1 ${isNarrow ? 'pb-20' : ''}`.trimEnd()}>
            <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
              {isSearching || isNarrow ? null : (
                <>
                  <DiscoverySpotlight
                    hideAvailable={view.hideAvailable}
                    key={view.kind}
                    kind={view.kind}
                    onSelect={choice.onSelect}
                  />
                  <FilterRow allowed={isOneLine ? allowed : undefined} view={view} />
                </>
              )}
              {listed}
            </div>
          </div>
          {inspected === null ? null : (
            <QuickInspect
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
            {current === undefined ? t('requests.notSetUp.none') : notSetUpMessage(t, current.kind)}
          </p>
          <WholeList />
        </>
      )}
      <TrailerModal
        isOpen={trailer !== null}
        onClose={() => setTrailer(null)}
        title={inspected?.title ?? ''}
        trailerId={trailer ?? ''}
      />
      {isNarrow && canBrowse ? (
        <DiscoveryDock allowed={allowed} formRef={searchForm} view={view} />
      ) : null}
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
  return (
    <DiscoveryFeedList
      {...choice}
      feed={feed}
      hideAvailable={view.hideAvailable}
      key={`${view.kind}:${feed}`}
      kind={view.kind}
      onShowAvailable={() => view.show({ hideAvailable: undefined }, { resetScroll: false })}
    />
  )
}

function FilterRow({
  allowed,
  view,
}: Readonly<{ allowed: readonly RemainingRequests[] | undefined; view: RequestsView }>) {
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
      <FilterTail allowed={allowed} view={view} />
    </div>
  )
}

function FilterTail({
  allowed,
  view,
}: Readonly<{
  /** Left out where the page says elsewhere what is left this week. */
  allowed: readonly RemainingRequests[] | undefined
  view: RequestsView
}>) {
  return (
    // On a line of its own its two parts go to either end of it.
    <div className="flex grow flex-wrap items-center justify-between gap-x-3 gap-y-2 @3xl:grow-0">
      <HideAvailable variant="chip" view={view} />
      {allowed === undefined ? null : <WeeklyQuota allowed={allowed} kind={view.kind} />}
    </div>
  )
}

/** The titles a search found, in the place of the feed. */
function SearchResults({
  filters,
  onBack,
  view,
  ...choice
}: Readonly<
  CandidateChoice & {
    filters: ReactNode
    onBack: () => void
    view: RequestsView
  }
>) {
  const t = useTranslate()
  const search = useQuery(searchRequestableQuery(view.kind, view.query))
  const shown = view.hideAvailable
    ? search.data?.filter((candidate) => !isAvailable(candidate))
    : search.data
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Button className="ps-2" onPress={onBack}>
            <Icon className="size-4 rotate-180 rtl:rotate-0" name="chevron" />
            {t('requests.search.back')}
          </Button>
          <p aria-live="polite" className="text-body-sm tabular-nums text-fg-muted">
            {shown === undefined ? null : t('requests.search.count', { count: shown.length })}
          </p>
        </div>
        {filters}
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

/**
 * Keeps one element where the reader sees it while the inspector beside the
 * grid opens or closes: the cards change rows then, and the one that was
 * pressed could end up far off screen.
 */
function useHeldPlace(): { hold: (element: Element | null) => void } {
  const held = useRef<Readonly<{ element: Element; top: number }> | null>(null)
  useLayoutEffect(() => {
    const place = held.current
    held.current = null
    if (place === null || !place.element.isConnected) return
    const moved = place.element.getBoundingClientRect().top - place.top
    if (moved !== 0) place.element.closest(pageScrollSelector)?.scrollBy({ top: moved })
  })
  return {
    hold: (element) => {
      const box = element?.getBoundingClientRect()
      const isSeen = box !== undefined && box.bottom > 0 && box.top < globalThis.innerHeight
      held.current =
        element !== null && box !== undefined && isSeen ? { element, top: box.top } : null
    },
  }
}

/**
 * Keeps what takes the keyboard focus clear of the feed tabs above and the dock
 * below, and toasts above that dock: the document scrolls on a phone, and both
 * lie over it.
 */
function useDockRoom(hasDock: boolean) {
  useEffect(() => {
    if (!hasDock) return
    const root = document.documentElement.style
    root.setProperty('scroll-padding-block', '7rem 6rem')
    root.setProperty('--page-dock-h', 'calc(3.5rem + max(0.75rem, env(safe-area-inset-bottom)))')
    return () => {
      root.removeProperty('--page-dock-h')
      root.removeProperty('scroll-padding-block')
    }
  }, [hasDock])
}
