import { Link, useLocation, useRouter } from '@tanstack/react-router'
import { useEffect, useRef, useState, type ReactNode } from 'react'

import type { LiveStatus } from '../api/live'
import type { SessionUser } from '../api/queries'
import { useMediaQuery, wideLayoutQuery } from '../design/use-media-query'
import { useTranslate } from '../i18n/i18n-context'
import { librarySearchDefaults } from '../routing/state'
import { Button, Drawer, Icon, SolarrMark, StatusPill, Tooltip } from '../ui'
import { AccountMenu } from './account-menu'
import { AppearanceControls } from './appearance-controls'
import { ShellCommandPalette } from './command-palette'
import { Nav, SidebarListsSubpages } from './nav'
import { defaultNavigationSections, type NavigationSection } from './navigation'
import { PageHeader } from './page-title'
import { usePermission } from './permissions'
import { readSidebarCollapsed, writeSidebarCollapsed } from './sidebar-preference'
import { StartLink } from './start-link'

export type AppShellProps = {
  title: string
  /**
   * Absent for the frame alone, which is what the prerendered shell is: one
   * document for every route can carry no route's content.
   */
  children?: ReactNode
  sections?: readonly NavigationSection[]
  /** Omitted where the shell is rendered without a host, as in tests. */
  live?: LiveStatus | undefined
  /** The signed-in account; absent for the frame alone and for key sessions. */
  account?: SessionUser | null | undefined
  /** The top bar's activity indicator, for an accepted session. */
  activity?: ReactNode
  /** Where the top bar leads back to; a title page leads back to the library. */
  back?: 'library' | undefined
  /** The page draws its own `h1` (a title page, beside its poster). */
  headingInPage?: boolean | undefined
}

type BrandProps = {
  /** The folded sidebar's brand: the mark alone, named for readers by the link. */
  mark?: boolean
  /**
   * Whether the brand leads home. Clicking the logo to get back is a habit the
   * shell honours; the sign-in frame has nowhere to lead before a session.
   * Home is the reader's start page, the Library unless chosen,
   * linked directly: `/` only redirects there, and a redirect hop is history
   * noise.
   */
  linked?: boolean
  onNavigate?: (() => void) | undefined
}

function Brand({ linked = true, mark = false, onNavigate }: Readonly<BrandProps>) {
  const t = useTranslate()
  const home = t('brand.home')
  const linkClass =
    '-m-1 flex min-w-0 items-center gap-3 rounded-md p-1 transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:bg-surface-sunken'
  if (mark) {
    // Alone in the rail the mark is the link's only content, so it is the
    // image that names it, as an <img alt> would inside a link.
    return (
      <Tooltip label={home} trigger="element">
        <StartLink className={linkClass} onClick={onNavigate} operatorOnly>
          <SolarrMark className="size-9" label={home} />
        </StartLink>
      </Tooltip>
    )
  }
  const identity = (
    <>
      <SolarrMark className="size-9" />
      <span className="min-w-0 text-title text-fg">{t('brand.name')}</span>
    </>
  )
  if (!linked) return <div className="flex min-w-0 items-center gap-3">{identity}</div>
  // No aria-label: the link's name is its visible text, so a reader who says
  // what they see still reaches it (WCAG 2.5.3 label in name).
  return (
    <StartLink className={linkClass} onClick={onNavigate} operatorOnly>
      {identity}
    </StartLink>
  )
}

/**
 * Whether the host is still pushing changes to this page.
 *
 * Silent while the stream is merely young: `connecting` is also what a healthy
 * stream with nothing to say looks like, and a badge that appears before it
 * means anything is a badge people learn to ignore. So there are two states
 * worth a reader's attention — it is working, or it stopped — and the second is
 * the one that explains why a page went quiet.
 *
 * The dot's pulse is decoration on top of a pill that already carries its own
 * word, and it is dropped entirely for a reader who asked for less motion.
 */
function LiveIndicator({ status }: Readonly<{ status: LiveStatus }>) {
  const t = useTranslate()
  if (status === 'connecting') return null
  const live = status === 'live'
  return (
    <StatusPill className="ms-auto" isPulsing={live} tone={live ? 'ok' : 'attention'}>
      <span role="status">
        {t(live ? 'shell.live' : 'shell.reconnecting')}
        <span className="sr-only">
          {' '}
          {t(live ? 'shell.liveDescription' : 'shell.reconnectingDescription')}
        </span>
      </span>
    </StatusPill>
  )
}

/**
 * The way back from a title to the library, in the top bar where the title's
 * name used to be.
 *
 * Opened from the library, it is the browser's own Back: that keeps the
 * reader's filters and the router restores where they had scrolled to.
 * Otherwise — a deep link, a search result, a click opening a new tab — it
 * stays an ordinary link to the library.
 */
function LibraryBackLink() {
  const t = useTranslate()
  const router = useRouter()
  const openedFromLibrary = useLocation({
    select: (location) => location.state.fromLibrary === true,
  })
  return (
    <Link
      aria-label={t('target.backToLibrary')}
      className="-mx-1 inline-flex min-h-6 shrink-0 items-center gap-1 rounded-sm px-1 text-body-sm text-fg-secondary underline decoration-transparent hover:text-fg hover:decoration-current"
      onClick={(event) => {
        const newTab = event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
        if (openedFromLibrary && !newTab) {
          event.preventDefault()
          router.history.back()
        }
      }}
      search={librarySearchDefaults}
      to="/library"
    >
      <Icon className="size-4 shrink-0 rotate-180 rtl:rotate-0" name="chevron" />
      {t('nav.library')}
    </Link>
  )
}

/**
 * Names the wide layout's page scroller for the router, which restores its
 * position on back and forward and returns it to the top on a new page, as it
 * does for the window below the wide breakpoint.
 */
const pageScrollAttribute = 'data-scroll-restoration-id'
const pageScrollId = 'page'
export const pageScrollSelector = `[${pageScrollAttribute}="${pageScrollId}"]`

/**
 * The application shell: one navigation model, one top bar of global things,
 * one content region that opens with the page's own heading. Above the wide
 * breakpoint navigation is a persistent sidebar running the full height, with
 * the top bar over the content column only; below it the same navigation is a
 * dismissable drawer. Only one of the two is ever in the document.
 */
export function AppShell({
  account,
  activity,
  back,
  children,
  headingInPage = false,
  live,
  sections,
  title,
}: AppShellProps) {
  const t = useTranslate()
  const isWide = useMediaQuery(wideLayoutQuery)
  const canDiscover = usePermission('discover.browse')
  const discoverLabel = t('requests.discover.title')
  const model = sections ?? defaultNavigationSections()
  const [collapsed, setCollapsed] = useState(readSidebarCollapsed)
  const header = useRef<HTMLElement>(null)
  const frame = useRef<HTMLDivElement>(null)
  // The bar's height, for what sticks below it (the selection toolbar).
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
  const fold = (next: boolean) => {
    setCollapsed(next)
    writeSidebarCollapsed(next)
  }
  const sidebarToggleLabel = t(collapsed ? 'shell.expandSidebar' : 'shell.collapseSidebar')

  return (
    // Two columns above the wide breakpoint. The frame is exactly the
    // viewport there: the page column scrolls on its own, so navigation never
    // scrolls away. Below it the drawer holds navigation and the document
    // scrolls as usual. Theme and density are the reader's preferences, on
    // Preferences with their other choices, not a footer under navigation.
    <div
      className={[
        'bg-surface text-fg',
        // Hidden while a prerendered /login waits for its sign-in frame.
        '[[data-prerender-sign-in]_&]:invisible',
        isWide
          ? [
              'grid h-dvh grid-rows-[minmax(0,1fr)] overflow-hidden',
              'transition-[grid-template-columns] ease-standard',
              'duration-[var(--solarr-duration-slow)]',
              collapsed
                ? 'grid-cols-[var(--spacing-nav-rail)_minmax(0,1fr)]'
                : 'grid-cols-[var(--spacing-nav)_minmax(0,1fr)]',
            ].join(' ')
          : 'flex min-h-dvh',
      ].join(' ')}
      ref={frame}
    >
      <a
        className="sr-only focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:z-40 focus:rounded-sm focus:bg-surface-raised focus:px-3 focus:py-2 focus:text-body focus:shadow-overlay"
        href="#main-content"
      >
        {t('shell.skipToContent')}
      </a>

      {isWide ? (
        // A landmark rather than a bare column: content outside every landmark
        // is content a screen-reader user has no way to jump to.
        // Clipped, and laid out at its unfolded width while unfolded, so the
        // column's width change reveals the content rather than reflowing it.
        // A window too short for the whole navigation scrolls it in place.
        <aside
          aria-label={t('shell.navigationLandmark')}
          className="col-start-1 row-start-1 flex min-w-0 flex-col gap-6 overflow-y-auto overflow-x-hidden border-e border-border/75 bg-surface-raised/60 p-4"
        >
          <div
            className={
              collapsed
                ? 'grid justify-items-center gap-5'
                : 'grid min-w-[calc(var(--spacing-nav)-2rem)] gap-5'
            }
          >
            <div
              className={
                collapsed
                  ? 'grid justify-items-center gap-3'
                  : 'flex items-center justify-between gap-2'
              }
            >
              <Brand mark={collapsed} />
              <Tooltip label={sidebarToggleLabel}>
                <Button
                  aria-label={sidebarToggleLabel}
                  onPress={() => fold(!collapsed)}
                  shape="icon"
                  variant="ghost"
                >
                  <Icon className="size-5 rtl:-scale-x-100" name="sidebar" />
                </Button>
              </Tooltip>
            </div>
            <div className={collapsed ? 'w-full' : undefined}>
              <Nav collapsed={collapsed} sections={model} />
            </div>
          </div>
          {canDiscover ? (
            <div
              className={
                collapsed
                  ? 'mt-auto grid w-full justify-items-center border-t border-border/75 pt-3'
                  : 'mt-auto min-w-[calc(var(--spacing-nav)-2rem)] border-t border-border/75 pt-3'
              }
            >
              <Tooltip isDisabled={!collapsed} label={discoverLabel} trigger="element">
                <Link
                  className={
                    collapsed
                      ? 'flex w-full min-w-0 items-center justify-center rounded-md px-0 py-row text-body text-fg-secondary transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:bg-surface-sunken hover:text-fg'
                      : 'flex min-w-0 items-center gap-3 rounded-md px-3 py-row text-body text-fg-secondary transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:bg-surface-sunken hover:text-fg'
                  }
                  to="/discover"
                >
                  <Icon className="size-5 shrink-0" name="compass" />
                  <span className={collapsed ? 'sr-only' : undefined}>{discoverLabel}</span>
                </Link>
              </Tooltip>
            </div>
          ) : null}
        </aside>
      ) : null}

      <div
        className={[
          'col-start-2 row-start-1 flex min-w-0 flex-1 flex-col',
          // Positioned, so an absolutely placed descendant (every React Aria
          // checkbox and radio hides its native input that way) is laid out in
          // this scroller. Unpositioned, those inputs escaped it and made the
          // document scrollable too; focusing one scrolled the document and
          // left a blank band below the page until the next wheel.
          isWide ? 'relative min-h-0 overflow-y-auto' : '',
        ]
          .join(' ')
          .trimEnd()}
        {...(isWide ? { [pageScrollAttribute]: pageScrollId } : {})}
      >
        {/* Global things only: the way back where there is one, search
            with its shortcut, then activity, live status and the account. The
            page names itself in the content below. */}
        <header
          ref={header}
          className="sticky top-0 z-20 flex min-h-14 min-w-0 flex-wrap items-center gap-2 border-b border-border/75 bg-surface/80 px-3 py-2 backdrop-blur-md sm:gap-3 sm:px-5"
        >
          {isWide ? null : (
            <>
              {model.length === 0 ? null : (
                <Drawer
                  closeLabel={t('shell.closeNavigation')}
                  label={t('shell.primaryNavigation')}
                  triggerLabel={t('shell.openNavigation')}
                >
                  {(close) => (
                    <div className="grid gap-6 p-4">
                      <Brand onNavigate={close} />
                      <Nav onNavigate={close} sections={model} />
                      {canDiscover ? (
                        <div className="border-t border-border/75 pt-3">
                          <Link
                            className="flex min-w-0 items-center gap-3 rounded-md px-3 py-row text-body text-fg-secondary transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:bg-surface-sunken hover:text-fg"
                            onClick={close}
                            to="/discover"
                          >
                            <Icon className="size-5 shrink-0" name="compass" />
                            <span>{discoverLabel}</span>
                          </Link>
                        </div>
                      ) : null}
                    </div>
                  )}
                </Drawer>
              )}
              <Brand mark />
            </>
          )}
          {/* A phone goes back by itself, and its bar has no room to spare. */}
          {back === 'library' && isWide ? <LibraryBackLink /> : null}
          {isWide ? <ShellCommandPalette isWide sections={model} /> : null}
          <div className="ms-auto flex min-w-0 flex-wrap items-center justify-end gap-2">
            {isWide ? null : <ShellCommandPalette isWide={false} sections={model} />}
            {/* Background activity: what is running and what just
                happened. Empty, as for the frame alone, it takes no room. */}
            <div className="flex items-center empty:hidden" data-shell-slot="activity">
              {activity}
            </div>
            {live === undefined ? null : <LiveIndicator status={live} />}
            {account === undefined || account === null ? null : <AccountMenu user={account} />}
          </div>
        </header>

        <main className="min-w-0 flex-1 p-3 sm:p-4 lg:p-6" id="main-content" tabIndex={-1}>
          <div className="mx-auto grid w-full max-w-7xl gap-4">
            {children === undefined || headingInPage ? null : <PageHeader title={title} />}
            <SidebarListsSubpages.Provider value={isWide && !collapsed}>
              {children}
            </SidebarListsSubpages.Provider>
          </div>
        </main>
      </div>
    </div>
  )
}

/**
 * The frame a reader without a session sees: product identity, the connect
 * form and the appearance controls, nothing else. Navigation and the title
 * search would only lead back here until the host accepts a key.
 */
export function SignInFrame({ children, title }: Readonly<{ children: ReactNode; title: string }>) {
  const t = useTranslate()
  return (
    <div className="grid min-h-dvh content-center justify-items-center gap-6 bg-surface px-4 py-8 text-fg">
      <main className="grid w-full max-w-md gap-6" id="main-content" tabIndex={-1}>
        <Brand linked={false} />
        <h1 className="sr-only">{title}</h1>
        {children}
      </main>
      <div aria-label={t('shell.appearanceLandmark')} className="w-full max-w-md" role="region">
        <AppearanceControls />
      </div>
    </div>
  )
}
