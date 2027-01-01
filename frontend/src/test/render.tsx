import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
} from '@tanstack/react-router'
import { render, type RenderResult } from '@testing-library/react'
import type { ReactNode } from 'react'

import { sessionKey, type Permission, type Role, type Session } from '../api/queries'
import { AppearanceProvider } from '../design/appearance-context'
import { I18nProvider } from '../i18n/i18n-context'
import { useSessionState } from '../shell/session-gate'
import type { LocaleTag } from '../i18n/locales'
import {
  PageActionsSlot,
  PageHeader,
  PageTitleProvider,
  usePageTitleInPage,
  usePageTitleOverride,
} from '../shell/page-title'

export type RenderOptions = {
  locale?: LocaleTag
  initialPath?: string
  /**
   * The session the host is taken to have answered, already in the cache as
   * the root gate leaves it. An administrator unless a test says otherwise;
   * `null` leaves the session unread, for tests that drive that read.
   */
  session?: Session | null
  /** The client to render with; the application's own when a test needs its cache rules. */
  queryClient?: QueryClient
  /** What a path draws, where a test needs the page itself; others draw nothing. */
  pages?: Readonly<Record<string, () => ReactNode>>
  /**
   * A pathless layout over some paths, as the route tree nests a section's
   * pages under the component they share (the Activity tabs).
   */
  layout?: { component: () => ReactNode; paths: readonly string[] }
}

const rolePermissions: Readonly<Record<Role, readonly Permission[]>> = {
  admin: [
    'library.manage',
    'library.read',
    'discover.browse',
    'requests.view',
    'settings.manage',
    'users.manage',
  ],
  editor: ['library.manage', 'library.read', 'discover.browse'],
  viewer: ['library.read', 'discover.browse'],
  requester: ['requests.own'],
}

/** A signed-in account's session, with the permissions its role carries (ADR-0054). */
export function sessionFor(role: Role, username = role === 'admin' ? 'admin' : role): Session {
  return {
    authenticated: true,
    externalSignIn: [],
    permissions: rolePermissions[role],
    principal: 'user',
    setupComplete: false,
    setupRequired: false,
    user: {
      authServerName: null,
      authSource: 'local',
      id: role === 'admin' ? 1 : role === 'editor' ? 2 : 3,
      role,
      username,
    },
    preferences: { libraryLayout: null },
    showsRequests: false,
    requestsEnabled: true,
  }
}

/**
 * The shell's page header, standing in for the shell itself.
 *
 * A page states its own heading through the title context (a target's is its
 * title), and the shell opens the content with it — unless the page draws that
 * `h1` itself, beside its poster. Rendering the one header here keeps a
 * component test asserting on the heading a reader sees, and gives a page's
 * `PageActions` the place beside it where they render.
 */
function PageHeading() {
  const title = usePageTitleOverride()
  const inPage = usePageTitleInPage()
  if (inPage) return null
  // A route names itself statically, which this harness has no routes for; its
  // page's actions still need the place beside the heading.
  return title === null ? <PageActionsSlot /> : <PageHeader title={title} />
}

/**
 * Renders inside the providers the shell depends on, plus a memory router whose
 * paths match the real navigation model so `Link` resolves without loading the
 * generated route tree.
 */
/** The language with the reader's date and clock styles, as the root provides it. */
function AccountI18n({ children, locale }: Readonly<{ children: ReactNode; locale: LocaleTag }>) {
  const session = useSessionState()
  const dates = session.kind === 'accepted' ? session.session.preferences?.dates : undefined
  return (
    <I18nProvider dates={dates} locale={locale}>
      {children}
    </I18nProvider>
  )
}

export function renderApp(ui: ReactNode, options: RenderOptions = {}): RenderResult {
  const locale = options.locale ?? 'en'
  const rootRoute = createRootRoute({
    component: () => (
      <AccountI18n locale={locale}>
        <AppearanceProvider>
          <PageTitleProvider>
            <PageHeading />
            {ui}
            <Outlet />
          </PageTitleProvider>
        </AppearanceProvider>
      </AccountI18n>
    ),
  })
  const routes = [
    '/',
    '/blocklist',
    '/calendar',
    '/cleanup',
    '/component-states',
    '/discover',
    '/discover/$kind/$namespace/$value',
    '/discover/people/$namespace/$value',
    '/history',
    '/import',
    '/library',
    '/library/$owner/$key',
    '/login',
    '/preferences',
    '/queue',
    '/requests',
    '/requests/$kind/$namespace/$value',
    '/requests/people/$namespace/$value',
    '/settings',
    '/settings/connect',
    '/settings/download-clients',
    '/settings/formats',
    '/settings/general',
    '/settings/indexers',
    '/settings/media-management',
    '/settings/media-servers',
    '/settings/metadata-sources',
    '/settings/profiles',
    '/settings/providers',
    '/settings/quality-sizes',
    '/settings/requests',
    '/settings/tags',
    '/settings/users',
    '/system',
    '/system/events',
    '/system/parse',
    '/system/status',
  ]
  const layout = options.layout
  const layoutRoute =
    layout === undefined
      ? null
      : createRoute({ component: layout.component, getParentRoute: () => rootRoute, id: '_layout' })
  const page = (path: string) => options.pages?.[path] ?? (() => null)
  const nested = routes.filter((path) => layout?.paths.includes(path) ?? false)
  const children = routes
    .filter((path) => !nested.includes(path))
    .map((path) => createRoute({ component: page(path), getParentRoute: () => rootRoute, path }))
  const router = createRouter({
    history: createMemoryHistory({ initialEntries: [options.initialPath ?? '/'] }),
    routeTree: rootRoute.addChildren(
      layoutRoute === null
        ? children
        : [
            ...children,
            layoutRoute.addChildren(
              nested.map((path) =>
                createRoute({ component: page(path), getParentRoute: () => layoutRoute, path }),
              ),
            ),
          ],
    ),
  })
  const queryClient =
    options.queryClient ?? new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const session = options.session === undefined ? sessionFor('admin') : options.session
  if (session !== null) queryClient.setQueryData(sessionKey, session)
  return render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}
