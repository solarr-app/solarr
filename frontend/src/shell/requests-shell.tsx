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
  /** Request submission/removal toasts, for an accepted session. */
  activity?: ReactNode
  /** The page draws its own `h1` (e.g. title detail or visually hidden on Discover). */
  headingInPage?: boolean | undefined
  /** True for the Requester role; false for admins/viewers visiting `/requests`. */
  isRequester: boolean
  /** Whether to fetch live request counts for the nav badge (only on matched request routes). */
  readCounts?: boolean | undefined
  requestsEnabled?: boolean | undefined
  /** False when requests are switched off or the route is closed/resolving. */
  showNav?: boolean | undefined
}

const navItemBase =
  'inline-flex min-w-0 items-center gap-2 rounded-md px-3 py-1.5 text-body transition-colors ease-standard duration-[var(--solarr-duration-fast)]'
const navItemActive =
  'bg-surface-selected font-semibold text-accent ring-1 ring-inset ring-accent/20'
const navItemInactive = 'text-fg-secondary hover:bg-surface-sunken hover:text-fg'

function RequestsBrand({ onNavigate }: Readonly<{ onNavigate?: (() => void) | undefined }>) {
  const t = useTranslate()
  return (
    <Link
      className="-m-1 inline-flex min-w-0 items-center gap-2.5 rounded-md p-1 transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:bg-surface-sunken"
      onClick={onNavigate}
      search={{}}
      to="/requests"
    >
      <SolarrMark className="size-8" />
      <span className="min-w-0 text-title text-fg">{t('brand.name')}</span>
      <span className="rounded-full bg-accent-surface px-2 py-0.5 text-label text-accent">
        {t('shell.requests.tag')}
      </span>
    </Link>
  )
}

type RequestsNavProps = {
  isRequester: boolean
  requestsCount: number | undefined
  stacked?: boolean
  onNavigate?: (() => void) | undefined
}

function RequestsNav({
  isRequester,
  onNavigate,
  requestsCount,
  stacked = false,
}: Readonly<RequestsNavProps>) {
  const t = useTranslate()
  const { pathname, searchStr } = useLocation({
    select: (location) => ({ pathname: location.pathname, searchStr: location.searchStr }),
  })
  const onRequestsIndex = pathname === '/requests'
  const isRequestsTab = onRequestsIndex && new URLSearchParams(searchStr).get('tab') === 'requests'
  const isDiscoverActive = onRequestsIndex && !isRequestsTab
  const onCalendar = pathname === '/calendar'

  const requestsLabel = isRequester ? t('requests.list.title') : t('requests.all.title')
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
            activeOptions={{ exact: true, includeSearch: true }}
            aria-current={isDiscoverActive ? 'page' : undefined}
            className={itemClass(isDiscoverActive)}
            onClick={onNavigate}
            search={{}}
            to="/requests"
          >
            {t('requests.discover.title')}
          </Link>
        </li>
        <li>
          <Link
            activeOptions={{ exact: true, includeSearch: true }}
            aria-current={isRequestsTab ? 'page' : undefined}
            className={itemClass(isRequestsTab)}
            onClick={onNavigate}
            search={{ tab: 'requests' }}
            to="/requests"
          >
            <span>{requestsLabel}</span>
            {requestsCount === undefined || requestsCount === 0 ? null : (
              <span
                className={
                  isRequestsTab
                    ? 'rounded-full bg-surface-raised px-1.5 py-0.5 text-label tabular-nums text-accent'
                    : 'rounded-full bg-surface-sunken px-1.5 py-0.5 text-label tabular-nums text-fg-secondary'
                }
              >
                {requestsCount}
              </span>
            )}
          </Link>
        </li>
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
 * Standalone top-bar shell for the requesting app: no operator sidebar, no
 * command palette, no activity monitor, and no live indicator. Used for
 * `/requests` (and title detail pages) for every role, and for all pages a
 * Requester can open.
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
  const header = useRef<HTMLElement>(null)
  const frame = useRef<HTMLDivElement>(null)

  const canShowNav = showNav && requestsEnabled
  const mine = useQuery({
    ...myRequestsQuery(),
    enabled: canShowNav && readCounts && isRequester,
  })
  const everyone = useQuery({
    ...allRequestsQuery(),
    enabled: canShowNav && readCounts && !isRequester && canViewAll,
  })
  const requestsCount = isRequester ? mine.data?.length : everyone.data?.length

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

  const showDrawer = !isWide && (canShowNav || !isRequester)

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
                <RequestsBrand onNavigate={close} />
                {canShowNav ? (
                  <RequestsNav
                    isRequester={isRequester}
                    onNavigate={close}
                    requestsCount={requestsCount}
                    stacked
                  />
                ) : null}
                {isRequester ? null : (
                  <div className="border-t border-border/75 pt-3">
                    <StartLink
                      className={`${navItemBase} ${navItemInactive} w-full justify-start py-row`}
                      onClick={close}
                      operatorOnly
                    >
                      <Icon className="size-4 shrink-0 rotate-180 rtl:rotate-0" name="chevron" />
                      <span>{t('shell.requests.backToAdmin')}</span>
                    </StartLink>
                  </div>
                )}
              </div>
            )}
          </Drawer>
        ) : null}

        <RequestsBrand />

        {isWide && canShowNav ? (
          <>
            <div aria-hidden="true" className="h-5 w-px bg-border-strong" />
            <RequestsNav isRequester={isRequester} requestsCount={requestsCount} />
          </>
        ) : null}

        <div className="ms-auto flex min-w-0 flex-wrap items-center justify-end gap-2">
          {isWide && !isRequester ? (
            <StartLink
              className="inline-flex h-control items-center gap-1.5 rounded-sm border border-border-strong bg-surface-raised px-3 text-body-sm font-medium text-fg-secondary shadow-raised transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:border-border-control hover:bg-surface-sunken hover:text-fg"
              onClick={undefined}
              operatorOnly
            >
              <Icon className="size-4 shrink-0 rotate-180 rtl:rotate-0" name="chevron" />
              <span>{t('shell.requests.admin')}</span>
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
