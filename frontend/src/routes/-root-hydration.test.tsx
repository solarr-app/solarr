import { act } from '@testing-library/react'
import { StrictMode } from 'react'
import { hydrateRoot, type Root as ReactRoot } from 'react-dom/client'
import { renderToString } from 'react-dom/server'
import { afterEach, beforeAll, expect, test, vi } from 'vite-plus/test'

import { loadCatalog } from '../i18n/catalog-loader'
import { pseudoCatalog } from '../test/pseudo'
import { Route } from './__root'

// Keep the real root document, locale provider and hydration boundary. Router
// effects and page contents are unrelated to the shared static shell's locale.
vi.mock('@tanstack/react-router', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@tanstack/react-router')>()),
  HeadContent: () => null,
  Outlet: () => null,
  Scripts: () => null,
  useLocation: () => ({ pathname: '/library' }),
  useMatches: () => [],
}))
vi.mock('../api/live', () => ({ useChangeFeed: () => undefined }))
// Watches the query client's session, which this document-only render has none of.
vi.mock('../api/session-sync', () => ({ useSessionSync: () => 0 }))
// Loaders read router and query state, which this document-only render lacks.
vi.mock('../shell/loading', () => ({ RouteProgress: () => null, SessionSplash: () => null }))
vi.mock('../shell/session-gate', () => ({
  UnreachableHost: () => null,
  useHostSilent: () => false,
  useSessionState: () => ({
    kind: 'accepted',
    session: {
      authenticated: true,
      permissions: ['library.read'],
      principal: 'user',
      setupComplete: false,
      setupRequired: false,
      showsRequests: false,
      requestsEnabled: false,
      user: { id: 3, role: 'viewer', username: 'viewer' },
    },
  }),
}))
vi.mock('../shell/app-shell', async () => {
  const { useTranslate } = await import('../i18n/i18n-context')
  return {
    AppShell: function LocaleProbe() {
      const t = useTranslate()
      return <nav>{t('nav.library')}</nav>
    },
  }
})

const Root = Route.options.component
if (Root === undefined) throw new Error('the root route has no document component')

// As the client entry does before it hydrates.
beforeAll(() => loadCatalog('en-XA'))

afterEach(() => {
  window.history.replaceState({}, '', '/')
  vi.restoreAllMocks()
})

test.each(['URL', 'browser'] as const)(
  '%s locale hydrates the actual English root before applying translated content',
  async (source) => {
    const original = document.documentElement.outerHTML
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {})
    const languages = vi.spyOn(navigator, 'languages', 'get').mockReturnValue(['en'])
    window.history.replaceState({}, '', '/')
    const markup = renderToString(<Root />)
    expect(markup).toContain('<nav>Library</nav>')
    document.open()
    document.write(markup)
    document.close()
    if (source === 'URL') window.history.replaceState({}, '', '/library?locale=en-XA')
    else languages.mockReturnValue(['en-XA'])

    const recovered: unknown[] = []
    let root: ReactRoot | undefined
    try {
      await act(async () => {
        root = hydrateRoot(
          document,
          <StrictMode>
            <Root />
          </StrictMode>,
          {
            onRecoverableError: (error) => recovered.push(error),
          },
        )
      })
      expect(document.documentElement.lang).toBe('en-XA')
      expect(document.querySelector('nav')?.textContent).toBe(pseudoCatalog['nav.library'])
      expect(recovered).toEqual([])
      expect(errors.mock.calls).toEqual([])
    } finally {
      await act(async () => root?.unmount())
      document.open()
      document.write(original)
      document.close()
    }
  },
)
