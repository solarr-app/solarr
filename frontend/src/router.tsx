import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import { createRouter } from '@tanstack/react-router'
import type { ReactNode } from 'react'

import { NotFoundPage } from './features/not-found-page'
import type { MessageKey } from './i18n/catalog'
import { routeTree } from './routeTree.gen'
import { deploymentBasePath } from './api/deployment'
import { createQueryClient } from './api/query-client'
import { allMediaKindsQuery, sessionKey, type Permission, type Session } from './api/queries'
import type { MediaKindRow } from './api/reads'
import { closeToRequesters, landingFor } from './routing/requester-access'
import { scrollRestorationKey } from './routing/library-return'
import { pageScrollSelector } from './shell/app-shell'

export type RouterContext = {
  queryClient: QueryClient
  /** Where signing in leads this reader; see `landingFor`. */
  landing: (session: Session, target: string) => string
}

export function getRouter() {
  const queryClient = createQueryClient()
  const router = createRouter({
    basepath: deploymentBasePath(),
    context: {
      landing: (session: Session, target: string): string => landingFor(router, session, target),
      queryClient,
    },
    defaultNotFoundComponent: NotFoundPage,
    defaultPreload: 'intent',
    defaultPreloadStaleTime: 0,
    // The remembered view comes from the session the root gate already read.
    // Media kinds come from the raw cache (queries.ts select only runs in observers).
    getScrollRestorationKey: (location) => {
      const cachedKinds = queryClient.getQueryData<readonly MediaKindRow[]>(
        allMediaKindsQuery().queryKey,
      )
      const enabledKinds =
        cachedKinds === undefined
          ? undefined
          : [
              ...new Set(
                cachedKinds.filter((kind) => kind.enabled).map((kind) => kind.presentationKind),
              ),
            ]
      return scrollRestorationKey(
        location,
        queryClient.getQueryData<Session>(sessionKey)?.preferences ?? null,
        enabledKinds,
      )
    },
    routeTree,
    scrollRestoration: true,
    scrollToTopSelectors: [pageScrollSelector],
    Wrap: ({ children }: Readonly<{ children: ReactNode }>) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    ),
  })
  closeToRequesters(router)
  return router
}

declare module '@tanstack/react-router' {
  /** Set by the library's links to a title, so its way back can be Back. */
  interface HistoryState {
    fromLibrary?: boolean
  }

  interface Register {
    router: ReturnType<typeof getRouter>
  }

  /** A route declares its own page heading; the shell renders it once. */
  interface StaticDataRouteOption {
    titleKey?: MessageKey
    /** Where the top bar leads back to from this page. */
    back?: 'library'
    /** A Requester may open this page; every other page is closed to them. */
    requester?: true
    /** Not yet a page for anyone else. */
    requesterOnly?: true
    /** A non-Requester needs this permission to open this page. */
    permission?: Permission
  }
}
