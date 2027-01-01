import { useQuery } from '@tanstack/react-query'
import { Link, useLocation } from '@tanstack/react-router'
import { useEffect, useRef, type ReactNode } from 'react'

import { allRequestsQuery, myRequestsQuery, type SessionUser } from '../api/queries'
import { useMediaQuery, wideLayoutQuery } from '../design/use-media-query'
import { useTranslate } from '../i18n/i18n-context'
import { calendarSearchDefaults } from '../routing/state'
import { Drawer, Icon, SolarrMark } from '../ui'
import { AccountMenu } from './account-menu'
import { PageHeader } from './page-title'
import { usePermission } from './permissions'
import { StartLink } from './start-link'

export type RequestsShellProps = {
  title: string
  children?: ReactNode
  account?: SessionUser | null | undefined
  /** Request submission/removal toasts, for roles permitted to submit or manage requests. */
  activity?: ReactNode
  /** The page draws its own `h1` (e.g. title detail or visually hidden on Discover). */
  headingInPage?: boolean | undefined
  /** True for the Requester role; false for operators visiting `/discover` or `/requests`. */
  isRequester: boolean
  /** Whether to fetch live request counts for the nav badge (on `/discover` and `/requests`). */
  readCounts?: boolean | undefined
  requestsEnabled?: boolean | undefined
  /** False when requests are switched off for a Requester or the route is closed/resolving. */
  showNav?: boolean | undefined
}

const navItemBase =
  'inline-flex min-w-0 items-center gap-2 rounded-md px-3 py-1.5 text-body transition-colors ease-standard duration-[var(--solarr-duration-fast)]'
const navItemActive =
  'bg-surface-selected font-semibold text-accent ring-1 ring-inset ring-accent/20'
const navItemInactive = 'text-fg-secondary hover:bg-surface-sunken hover:text-fg'

function FrontendBrand({ onNavigate }: Readonly<{ onNavigate?: (() => void) | undefined }>) {
  const t = useTranslate()
  return (
    <Link
      className="-m-1 inline-flex min-w-0 items-center gap-2.5 rounded-md p-1 transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:bg-surface-sunken"
      onClick={onNavigate}
      search={{}}
      to="/discover"
    >
      <SolarrMark className="size-8" />
      <span className="min-w-0 text-title text-fg">{t('brand.name')}</span>
    </Link>
  )
}

type RequestsNavProps = {
  canShowRequestsTab: boolean
  isRequester: boolean
  useOwnRequests: boolean
  requestsCount: number | undefined
  stacked?: boolean
  onNavigate?: (() => void) | undefined
}

function RequestsNav({
  canShowRequestsTab,
  isRequester,
  onNavigate,
  requestsCount,
  stacked = false,
  useOwnRequests,
}: Readonly<RequestsNavProps>) {
  const t = useTranslate()
  const pathname = useLocation({ select: (location) => location.pathname })
  const isDiscoverActive = pathname === '/discover' || pathname.startsWith('/discover/')
  const isRequestsActive = pathname === '/requests'
  const onCalendar = pathname === '/calendar'

  const requestsLabel = useOwnRequests ? t('requests.list.title') : t('requests.all.title')
  const itemClass = (active: boolean) =>
    `${navItemBase} ${stacked ? 'w-full justify-start py-row' : ''} ${
      active ? navItemActive : navItemInactive
    }`.trim()

  return (
    <nav aria-label={t('shell.primaryNavigation')} className="min-w-0">
      <ul
        className={
          stacked ? 'grid list-none gap-0.5 p-0' : 'flex list-none flex-wrap items-center gap-1 p-0'
        }
      >
        <li>
          <Link
            aria-current={isDiscoverActive ? 'page' : undefined}
            className={itemClass(isDiscoverActive)}
            onClick={onNavigate}
            search={{}}
            to="/discover"
          >
            {t('requests.discover.title')}
          </Link>
        </li>
        {canShowRequestsTab ? (
          <li>
            <Link
              aria-current={isRequestsActive ? 'page' : undefined}
              className={itemClass(isRequestsActive)}
              onClick={onNavigate}
              search={{}}
              to="/requests"
            >
              <span>{requestsLabel}</span>
              {requestsCount === undefined || requestsCount === 0 ? null : (
                <span
                  className={
                    isRequestsActive
                      ? 'rounded-full bg-surface-raised px-1.5 py-0.5 text-label tabular-nums text-accent'
                      : 'rounded-full bg-surface-sunken px-1.5 py-0.5 text-label tabular-nums text-fg-secondary'
                  }
                >
                  {requestsCount}
                </span>
              )}
            </Link>
          </li>
        ) : null}
        {isRequester ? (
          <li>
            <Link
              aria-current={onCalendar ? 'page' : undefined}
              className={itemClass(onCalendar)}
              onClick={onNavigate}
              search={calendarSearchDefaults()}
              to="/calendar"
            >
              {t('nav.calendar')}
            </Link>
          </li>
        ) : null}
      </ul>
    </nav>
  )
}

/**
 * Standalone top-bar shell for the Frontend (`/discover`, `/discover/*`,
 * `/requests`, and all Requester pages): no operator sidebar, no command
 * palette, no activity monitor, and no live indicator.
 */
export function RequestsShell({
  account,
  activity,
  children,
  headingInPage = false,
  isRequester,
  readCounts = true,
  requestsEnabled = true,
  showNav = true,
  title,
}: Readonly<RequestsShellProps>) {
  const t = useTranslate()
  const isWide = useMediaQuery(wideLayoutQuery)
  const canViewAll = usePermission('requests.view')
  const canManageLibrary = usePermission('library.manage')
  const canReadLibrary = usePermission('library.read')
  const hasDiscoverBrowse = usePermission('discover.browse')
  const header = useRef<HTMLElement>(null)
  const frame = useRef<HTMLDivElement>(null)

  const canShowNav = showNav && (isRequester ? requestsEnabled : hasDiscoverBrowse)
  const canShowRequestsTab = isRequester ? requestsEnabled : canViewAll || canManageLibrary
  const useOwnRequests = isRequester || (!canViewAll && canManageLibrary)

  const mine = useQuery({
    ...myRequestsQuery(),
    enabled: canShowNav && readCounts && canShowRequestsTab && useOwnRequests,
  })
  const everyone = useQuery({
    ...allRequestsQuery(),
    enabled: canShowNav && readCounts && !isRequester && canViewAll,
  })
  const requestsCount = useOwnRequests ? mine.data?.length : everyone.data?.length

  // Publish the sticky header height so mobile's PhoneFilterBar sticks cleanly beneath it.
  useEffect(() => {
    const bar = header.current
    const root = frame.current
    if (bar === null || root === null || typeof ResizeObserver === 'undefined') return
    const publish = () => root.style.setProperty('--shell-bar-h', `${bar.offsetHeight}px`)
    publish()
    const observer = new ResizeObserver(publish)
    observer.observe(bar)
    return () => observer.disconnect()
  }, [])

  const showDrawer = !isWide && (canShowNav || canReadLibrary)

  return (
    <div
      className="flex min-h-dvh flex-col bg-surface text-fg [[data-prerender-sign-in]_&]:invisible"
      ref={frame}
    >
      <a
        className="sr-only focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:z-40 focus:rounded-sm focus:bg-surface-raised focus:px-3 focus:py-2 focus:text-body focus:shadow-overlay"
        href="#main-content"
      >
        {t('shell.skipToContent')}
      </a>

      <header
        className="sticky top-0 z-20 flex min-h-14 min-w-0 flex-wrap items-center gap-2 border-b border-border/75 bg-surface/80 px-3 py-2 backdrop-blur-md sm:gap-3 sm:px-5"
        ref={header}
      >
        {showDrawer ? (
          <Drawer
            closeLabel={t('shell.closeNavigation')}
            label={t('shell.primaryNavigation')}
            triggerLabel={t('shell.openNavigation')}
          >
            {(close) => (
              <div className="grid gap-5 p-4">
                <FrontendBrand onNavigate={close} />
                {canShowNav ? (
                  <RequestsNav
                    canShowRequestsTab={canShowRequestsTab}
                    isRequester={isRequester}
                    onNavigate={close}
                    requestsCount={requestsCount}
                    stacked
                    useOwnRequests={useOwnRequests}
                  />
                ) : null}
                {canReadLibrary ? (
                  <div className="border-t border-border/75 pt-3">
                    <StartLink
                      className={`${navItemBase} ${navItemInactive} w-full justify-start py-row`}
                      onClick={close}
                      operatorOnly
                    >
                      <Icon className="size-4 shrink-0 rotate-180 rtl:rotate-0" name="chevron" />
                      <span>{t('shell.manage')}</span>
                    </StartLink>
                  </div>
                ) : null}
              </div>
            )}
          </Drawer>
        ) : null}

        <FrontendBrand />

        {isWide && canShowNav ? (
          <>
            <div aria-hidden="true" className="h-5 w-px bg-border-strong" />
            <RequestsNav
              canShowRequestsTab={canShowRequestsTab}
              isRequester={isRequester}
              requestsCount={requestsCount}
              useOwnRequests={useOwnRequests}
            />
          </>
        ) : null}

        <div className="ms-auto flex min-w-0 flex-wrap items-center justify-end gap-2">
          {isWide && canReadLibrary ? (
            <StartLink
              className="inline-flex h-control items-center gap-1.5 rounded-sm border border-border-strong bg-surface-raised px-3 text-body-sm font-medium text-fg-secondary shadow-raised transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:border-border-control hover:bg-surface-sunken hover:text-fg"
              onClick={undefined}
              operatorOnly
            >
              <Icon className="size-4 shrink-0 rotate-180 rtl:rotate-0" name="chevron" />
              <span>{t('shell.manage')}</span>
            </StartLink>
          ) : null}
          <div className="flex items-center empty:hidden" data-shell-slot="activity">
            {activity}
          </div>
          {account === undefined || account === null ? null : <AccountMenu user={account} />}
        </div>
      </header>

      <main className="min-w-0 flex-1 p-3 sm:p-4 lg:p-6" id="main-content" tabIndex={-1}>
        <div className="mx-auto grid w-full max-w-7xl gap-4">
          {children === undefined || headingInPage ? null : <PageHeader title={title} />}
          {children}
        </div>
      </main>
    </div>
  )
}
