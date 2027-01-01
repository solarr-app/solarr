import {
  HeadContent,
  Navigate,
  Outlet,
  Scripts,
  createRootRouteWithContext,
  redirect,
  useLocation,
  useMatches,
} from '@tanstack/react-router'
import { useEffect, type ReactNode } from 'react'

import { deploymentBasePath } from '../api/deployment'
import { useChangeFeed } from '../api/live'
import { isRequester, isSignedIn, sessionQuery } from '../api/queries'
import { useSessionSync } from '../api/session-sync'
import { appearanceBootstrapScript } from '../design/appearance'
import { AppearanceProvider } from '../design/appearance-context'
import type { MessageKey } from '../i18n/catalog'
import { loadedLocale } from '../i18n/catalog-loader'
import { I18nProvider, useTranslate } from '../i18n/i18n-context'
import { detectLocale, sourceLocale, type LocaleTag } from '../i18n/locales'
import type { RouterContext } from '../router'
import { isClosedTo, isRequesterBlockedOff } from '../routing/requester-access'
import { ActivityCenter } from '../shell/activity'
import { NotFoundPage } from '../features/not-found-page'
import { RemovalNotices } from '../features/removal-notices'
import { RequestNotices } from '../features/requests/request-notices'
import { RequestsOffPage } from '../features/requests/requests-off-page'
import { AppShell, SignInFrame } from '../shell/app-shell'
import { RequestsShell } from '../shell/requests-shell'
import { defaultNavigationSections, permittedSections } from '../shell/navigation'
import { useHydrated } from '../shell/hydration'
import { RouteProgress, SessionSplash } from '../shell/loading'
import {
  PageTitleProvider,
  useDocumentTitle,
  usePageTabTitle,
  usePageTitleInPage,
  usePageTitleOverride,
} from '../shell/page-title'
import { UnreachableHost, useHostSilent, useSessionState } from '../shell/session-gate'
import stylesheet from '../design/tokens.css?url'

export const Route = createRootRouteWithContext<RouterContext>()({
  /**
   * The authentication gate.
   *
   * Every page below this one opens with a host read, so an unauthenticated
   * visit would throw a 401 out of the route loader and render an error where
   * the key form should be. Checking the session here means a loader only ever
   * runs for a reader the host already accepts.
   */
  beforeLoad: async ({ context, location }) => {
    if (location.pathname === '/login') return
    let accepted: boolean
    try {
      accepted = isSignedIn(await context.queryClient.ensureQueryData(sessionQuery()))
    } catch {
      // The host did not answer, so it has not refused this reader either. The
      // shell renders the failure with a retry rather than the connect form:
      // sending someone to re-enter a key would be this host blaming them for
      // its own silence.
      return
    }
    if (!accepted) {
      throw redirect({ search: { redirect: location.href }, to: '/login' })
    }
  },
  component: Root,
  head: () => ({
    links: [
      { href: stylesheet, rel: 'stylesheet' },
      // The SVG mark for browsers that take one; the .ico for those that do
      // not, which is also what anything asking for /favicon.ico gets.
      { href: `${deploymentBasePath()}/favicon.ico`, rel: 'icon', sizes: '32x32' },
      { href: `${deploymentBasePath()}/favicon.svg`, rel: 'icon', type: 'image/svg+xml' },
      {
        crossOrigin: 'use-credentials',
        href: `${deploymentBasePath()}/manifest.webmanifest`,
        rel: 'manifest',
      },
      {
        href: `${deploymentBasePath()}/apple-touch-icon.png`,
        rel: 'apple-touch-icon',
        sizes: '180x180',
      },
    ],
    meta: [
      { charSet: 'utf-8' },
      { content: 'width=device-width, initial-scale=1', name: 'viewport' },
      { content: '#09090b', name: 'theme-color' },
      { content: 'yes', name: 'apple-mobile-web-app-capable' },
      { content: 'Solarr', name: 'apple-mobile-web-app-title' },
      { title: 'Solarr' },
    ],
    scripts: [{ children: appearanceBootstrapScript }, { children: signInBootstrapScript }],
  }),
})

/**
 * The prerender is one document for every route, so on /login it would paint
 * the full shell before the sign-in frame hydrates. Marking the document first
 * hides that frame for the moment it is on screen; Shell clears the mark.
 */
const signInBootstrapScript = `if (/\\/login\\/?$/.test(location.pathname)) document.documentElement.setAttribute('data-prerender-sign-in', '')`

function Root() {
  // Every URL starts from the same English prerender. Apply the requested
  // locale after hydration so both the document and navigation initially agree.
  const hydrated = useHydrated()
  const locale = hydrated
    ? loadedLocale(
        detectLocale(globalThis.location?.search ?? '', globalThis.navigator?.languages ?? []),
      )
    : sourceLocale
  // The reader's date and clock styles, once the session is read.
  const session = useSessionState()
  const dates = session.kind === 'accepted' ? session.session.preferences?.dates : undefined
  return (
    <Document lang={locale}>
      <I18nProvider dates={dates} locale={locale}>
        <AppearanceProvider>
          <PageTitleProvider>
            <Shell />
          </PageTitleProvider>
        </AppearanceProvider>
      </I18nProvider>
    </Document>
  )
}

/**
 * The deepest match that declares a title owns the page heading, and the
 * deepest page says where the top bar leads back to. Whether the page draws
 * that heading itself is the page's own statement (`useStatePageTitle`).
 */
function usePageIdentity(): {
  titleKey: MessageKey
  back: 'library' | undefined
} {
  const matches = useMatches()
  const page = matches.at(-1)?.staticData
  let titleKey: MessageKey = 'brand.name'
  for (let index = matches.length - 1; index >= 0; index -= 1) {
    const declared = matches[index]?.staticData.titleKey
    if (declared !== undefined) {
      titleKey = declared
      break
    }
  }
  return { back: page?.back, titleKey }
}

/**
 * One change-feed subscription for the whole authenticated application.
 *
 * Mounted here rather than per page: this component outlives every navigation,
 * so the stream is opened once and the notices that arrive while a person is
 * between screens are not the ones that get lost.
 */
function Shell() {
  const t = useTranslate()
  const { back, titleKey } = usePageIdentity()
  const stated = usePageTitleOverride()
  const headingInPage = usePageTitleInPage()
  const title = stated ?? t(titleKey)
  const tab = usePageTabTitle()
  useDocumentTitle(tab ?? title, t('brand.name'))
  const location = useLocation()
  const matches = useMatches()
  const generation = useSessionSync()
  // Already resolved by the gate above; read from the cache, never refetched
  // here, so the shell renders the answer the route was admitted on.
  const session = useSessionState()
  // A Requester's pages ask again by themselves: the feed and the activity
  // notices name titles from the whole library, and the host refuses both.
  const requester = session.kind === 'accepted' && isRequester(session.session)
  const live = useChangeFeed(session.kind === 'accepted' && !requester)
  // A proxy may hold back or cut the feed while the host answers everything
  // else. The pages then poll, and nothing is wrong that a reader could mend.
  const isHostSilent = useHostSilent()
  const shownLive = live === 'reconnecting' && !isHostSilent ? 'connecting' : live
  const hydrated = useHydrated()
  // Nothing route-dependent before hydration.
  //
  // The prerendered shell is one document for every route, so any text it
  // carries is text some other route contradicts on hydration — React then
  // discards and re-renders the tree on every load. Rendering the frame first
  // and its route-dependent contents on the next commit makes the browser's
  // first render the one the prerender already produced.
  useEffect(() => {
    if (hydrated) document.documentElement.removeAttribute('data-prerender-sign-in')
  }, [hydrated])
  if (!hydrated) return <AppShell title="" />
  // The same gate, enforced where rendering happens rather than only where
  // loading does. `beforeLoad` does not re-run for a match the SPA hydrated
  // from its prerendered shell, so a route whose page needs no host read —
  // Preferences is one — would otherwise render the application to a
  // reader this host has not accepted.
  if (session.kind === 'refused' && location.pathname !== '/login') {
    return <Navigate replace search={{ redirect: location.href }} to="/login" />
  }
  // Regardless of session: a successful connect marks the session accepted a
  // moment before it navigates away, and the frame must not switch under it.
  if (location.pathname === '/login') {
    return (
      <SignInFrame title={title}>
        <Outlet />
      </SignInFrame>
    )
  }
  if (session.kind === 'unreachable' && location.pathname !== '/login') {
    // Unreachable, not refused: the shell stands and the reader can try again.
    return (
      <AppShell title={title}>
        <UnreachableHost message={session.message} onRetry={session.retry} />
      </AppShell>
    )
  }
  const signedIn = session.kind === 'accepted' ? session.session : null
  // While the session resolves the splash covers the frame, and the page stays
  // mounted beneath it, hidden and inert, out of reach of focus and assistive
  // technology. Its loader waits for the session, which decides whether the
  // page may be loaded at all. A reader the host refuses is sent to sign in.
  const resolving = session.kind === 'pending'
  // The route's own gate decides on every load; this covers the moment between
  // another account answering and its load, so the page is never drawn for it.
  // While requests are off, a Requester sees one page at every address except
  // Preferences instead of not-found or another role's pages.
  const requestsOff = signedIn !== null && isRequesterBlockedOff(signedIn, matches)
  const closed =
    !requestsOff &&
    signedIn !== null &&
    isClosedTo(signedIn, matches, location.search as Record<string, unknown>)
  const matchedRouteId = matches.at(-1)?.routeId
  const onRequestsRoute =
    matchedRouteId === '/requests/' ||
    matchedRouteId === '/requests/$kind/$namespace/$value' ||
    matchedRouteId === '/requests/people/$namespace/$value'
  const onDiscoverRoute =
    matchedRouteId === '/discover/' ||
    matchedRouteId === '/discover/$kind/$namespace/$value' ||
    matchedRouteId === '/discover/people/$namespace/$value'
  const useRequestsShell =
    signedIn !== null && (requester || ((onRequestsRoute || onDiscoverRoute) && !closed))
  const showRequestNotices =
    signedIn !== null &&
    (signedIn.permissions.includes('requests.view') ||
      signedIn.permissions.includes('library.manage') ||
      (requester && signedIn.requestsEnabled))
  const shellTitle = requestsOff
    ? t('page.requests.title')
    : closed
      ? t('page.notFound.title')
      : title
  const shellHeadingInPage = requestsOff ? resolving : headingInPage || resolving
  const content = (
    <>
      {resolving ? <SessionSplash /> : null}
      <div
        aria-hidden={resolving || undefined}
        className={resolving ? 'invisible contents' : 'contents'}
        inert={resolving}
      >
        {requestsOff ? <RequestsOffPage /> : closed ? <NotFoundPage /> : <Outlet />}
      </div>
    </>
  )
  return (
    <>
      {resolving ? null : <RouteProgress />}
      {useRequestsShell ? (
        <RequestsShell
          // Another account gets pages of its own, not what these have drawn.
          key={generation}
          account={signedIn.user}
          activity={showRequestNotices ? <RequestNotices /> : null}
          headingInPage={shellHeadingInPage}
          isRequester={requester}
          readCounts={onRequestsRoute || onDiscoverRoute}
          requestsEnabled={signedIn.requestsEnabled}
          showNav={!resolving && !requestsOff && !closed}
          title={shellTitle}
        >
          {content}
        </RequestsShell>
      ) : (
        <AppShell
          // Another account gets pages of its own, not what these have drawn.
          key={generation}
          account={signedIn?.user}
          activity={
            signedIn === null ? null : (
              <>
                <ActivityCenter live={live} muted={signedIn.preferences?.mutedNotices ?? []} />
                {signedIn.permissions.includes('library.manage') ? <RemovalNotices /> : null}
                {showRequestNotices ? <RequestNotices /> : null}
              </>
            )
          }
          back={back}
          // The splash names nothing yet; the page's heading arrives with it.
          headingInPage={shellHeadingInPage}
          live={shownLive}
          title={shellTitle}
          {...(signedIn === null
            ? {}
            : {
                sections: permittedSections(defaultNavigationSections(), signedIn.permissions, {
                  requestsEnabled: signedIn.requestsEnabled,
                }),
              })}
        >
          {content}
        </AppShell>
      )}
    </>
  )
}

function Document({ children, lang }: Readonly<{ children: ReactNode; lang: LocaleTag }>) {
  return (
    // The appearance bootstrap stamps the token attributes onto this element
    // before hydration, which is the point: it prevents a theme flash. React
    // compares against the mutated DOM, so the difference is expected here.
    <html lang={lang} suppressHydrationWarning>
      <head>
        <HeadContent />
      </head>
      <body>
        {children}
        <Scripts />
      </body>
    </html>
  )
}
