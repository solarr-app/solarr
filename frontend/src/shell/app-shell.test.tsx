import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Link } from '@tanstack/react-router'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, expect, test, vi } from 'vite-plus/test'

import { mediaKinds } from '../test/media-kinds'
import { wideLayoutQuery } from '../design/use-media-query'
import type { MessageKey } from '../i18n/catalog'
import { loadCatalog } from '../i18n/catalog-loader'
import { expectNoAccessibilityViolations } from '../test/axe'
import { setMedia } from '../test/media'
import { pseudoCatalog } from '../test/pseudo'
import { renderApp, sessionFor } from '../test/render'
import { Route as PreferencesRoute } from '../routes/preferences.lazy'
import { Route as SettingsRoute } from '../routes/settings'
import { AppShell, SignInFrame } from './app-shell'
import { PageActions, usePageTabTitle } from './page-title'
import { navigationSections, permittedSections } from './navigation'
import { sidebarStorageKey } from './sidebar-preference'
import { sectionIcons } from './nav'

beforeAll(() => loadCatalog('en-XA'))

const fullModel = navigationSections({ includeComponentStates: true })

/**
 * The shell's own navigation, observed rather than followed.
 *
 * `renderApp`'s routes render nothing, so a real navigation leaves no mark to
 * assert on. Only the hook is replaced; `Link`, the router and everything else
 * the shell uses stay the real thing.
 */
const navigate = vi.hoisted(() => vi.fn())
vi.mock('@tanstack/react-router', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@tanstack/react-router')>()),
  useNavigate: () => navigate,
}))

function stubLibrary(
  rows: readonly Record<string, unknown>[],
  candidates: readonly Record<string, unknown>[] = [],
) {
  const fetchMock = vi.fn((input: string | URL | Request, init?: RequestInit) => {
    const raw = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const pathname = new URL(raw, 'http://solarr.invalid').pathname
    if (pathname === '/api/v1/media-kinds') {
      return Promise.resolve(Response.json(mediaKinds))
    }
    if (pathname === '/api/v1/metadata/search') {
      return Promise.resolve(Response.json({ candidates, unavailable: [] }))
    }
    if (pathname === '/api/v1/root-folders') {
      return Promise.resolve(Response.json([{ id: 1, name: 'Movies', path: '/movies' }]))
    }
    if (pathname === '/api/v1/quality-profiles') {
      return Promise.resolve(
        Response.json([
          {
            cutoff: null,
            cutoff_format_score: 0,
            domain: 'video',
            format_scores: {},
            groups: [['webdl-1080p']],
            id: 1,
            key: 'hd-1080p',
            language: null,
            min_format_score: 0,
            min_upgrade_format_score: 1,
            name: 'HD-1080p',
            upgrade_allowed: true,
          },
        ]),
      )
    }
    const method = input instanceof Request ? input.method : (init?.method ?? 'GET')
    if (pathname === '/api/v1/library' && method === 'POST') {
      return Promise.resolve(
        Response.json({
          created: true,
          key: 'dune',
          kind: 'movie',
          owner: 'movie',
          target: 'movie/dune',
        }),
      )
    }
    if (pathname === '/api/v1/session/preferences') {
      return Promise.resolve(Response.json({ library: { default_layout: null } }))
    }
    if (pathname === '/api/v1/library') {
      const searchParams = new URL(raw, 'http://solarr.invalid').searchParams
      if (searchParams.get('page_size') === '1') {
        return Promise.resolve(
          Response.json({ items: [], page: 1, page_size: 1, pages: 1, total: 0 }),
        )
      }
      return Promise.resolve(
        Response.json({ items: rows, page: 1, page_size: 6, pages: 1, total: rows.length }),
      )
    }
    return Promise.resolve(Response.json({ detail: 'no' }, { status: 404 }))
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function metadataCandidate(overrides: Readonly<Record<string, unknown>> = {}) {
  return {
    abridged: null,
    authors: [],
    held: null,
    id: '438631',
    kind: 'movie',
    narrators: [],
    namespace: 'tmdb',
    overview: 'Paul Atreides arrives on Arrakis.',
    poster: false,
    title: 'Dune',
    year: 2021,
    ...overrides,
  }
}

function libraryRow(overrides: Readonly<Record<string, unknown>> = {}) {
  return {
    details: null,
    file_count: 1,
    item_count: 1,
    key: 'babylon-5',
    kind: 'series',
    missing_count: 0,
    monitored: true,
    owner: 'tv',
    poster: false,
    target: 'tv/babylon-5',
    title: 'Babylon 5',
    year: 1993,
    ...overrides,
  }
}

afterEach(() => {
  navigate.mockClear()
  localStorage.clear()
})

/** Pseudo catalogs are partial by type; every key used here exists. */
const pseudo = (key: MessageKey): string => pseudoCatalog[key] ?? ''

function shell() {
  return (
    <AppShell sections={fullModel} title="Library">
      <p>page content</p>
    </AppShell>
  )
}

test('the wide layout shows one persistent navigation and no drawer', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const { container } = renderApp(shell(), { initialPath: '/library' })

  const nav = await screen.findByRole('navigation', { name: 'Sections' })
  // The library is the home: the first section, and no separate overview.
  const links = within(nav).getAllByRole('link')
  expect(links[0]).toHaveAccessibleName('Library')
  expect(links[0]).toHaveAttribute('href', '/library')
  expect(within(nav).queryByRole('link', { name: 'Overview' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Sections' })).not.toBeInTheDocument()
  expect(screen.getByRole('main')).toHaveAttribute('id', 'main-content')
  const current = within(nav).getByRole('link', { name: 'Library' })
  expect(current.className).toContain('bg-surface-selected')
  expect(current.className).toContain('text-accent')
  expect(within(nav).getByRole('link', { name: 'Component states' }).className).toContain(
    'text-fg-secondary',
  )
  await expectNoAccessibilityViolations(container)
})

test('the skip link is the first tab stop and points at the content region', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const user = userEvent.setup()
  renderApp(shell())

  await user.tab()
  const skip = screen.getByRole('link', { name: 'Skip to content' })
  expect(skip).toHaveFocus()
  expect(skip).toHaveAttribute('href', '#main-content')
})

test('a narrow screen collapses navigation into a keyboard-operable drawer', async () => {
  setMedia({ [wideLayoutQuery]: false })
  const user = userEvent.setup()
  const { container } = renderApp(shell())

  expect(screen.queryByRole('navigation')).not.toBeInTheDocument()
  const trigger = await screen.findByRole('button', { name: 'Sections' })

  await user.tab()
  await user.tab()
  expect(trigger).toHaveFocus()
  await user.keyboard('{Enter}')

  const drawer = await screen.findByRole('dialog', { name: 'Sections' })
  expect(within(drawer).getByRole('navigation', { name: 'Sections' })).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await user.keyboard('{Escape}')
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  await waitFor(() => {
    expect(trigger).toHaveFocus()
  })
})

test('theme and density are chosen on Preferences, not under the navigation', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const user = userEvent.setup()
  const { unmount } = renderApp(shell(), { initialPath: '/library' })
  await screen.findByRole('navigation', { name: 'Sections' })
  // The sidebar is navigation only; its height goes to the sections.
  expect(screen.queryByRole('button', { name: /Theme/ })).toBeNull()
  expect(screen.queryByRole('radio', { name: 'Compact' })).toBeNull()
  expect(screen.queryByRole('region', { name: 'Appearance' })).toBeNull()
  unmount()

  const Preferences = PreferencesRoute.options.component
  if (Preferences === undefined) throw new Error('the preferences route lost its page')
  const { container } = renderApp(<Preferences />, { initialPath: '/preferences' })
  const appearance = await screen.findByRole('region', { name: 'Appearance' })
  expect(appearance).toHaveTextContent('Saved on this browser only')
  await user.click(within(appearance).getByRole('button', { name: /Theme/ }))
  await user.click(await screen.findByRole('option', { name: 'High contrast' }))
  // Applied at once, with no save, as before.
  expect(document.documentElement.dataset.theme).toBe('high-contrast')
  await user.click(within(appearance).getByRole('radio', { name: 'Compact' }))
  expect(document.documentElement.dataset.density).toBe('compact')
  await expectNoAccessibilityViolations(container)
})

test('a narrow screen’s Sections menu holds navigation only', async () => {
  setMedia({ [wideLayoutQuery]: false })
  const user = userEvent.setup()
  renderApp(shell(), { initialPath: '/library' })
  await user.click(await screen.findByRole('button', { name: 'Sections' }))
  const drawer = await screen.findByRole('dialog', { name: 'Sections' })
  expect(within(drawer).queryByRole('radio', { name: 'Compact' })).toBeNull()
})

test('pseudo-localized and long strings render in full without a second navigation', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const { container } = renderApp(shell(), { locale: 'en-XA' })

  const nav = await screen.findByRole('navigation', { name: pseudo('shell.primaryNavigation') })
  expect(within(nav).getByRole('link', { name: pseudo('nav.library') })).toBeInTheDocument()
  expect(nav.className).toContain('min-w-0')
  expect(screen.getAllByRole('navigation')).toHaveLength(1)
  expect(screen.getByText(pseudo('brand.name'))).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('the shell searches the library and Enter opens the target that was chosen', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubLibrary([
    libraryRow(),
    libraryRow({
      key: 'arrival',
      kind: 'movie',
      owner: 'movie',
      target: 'movie/arrival',
      title: 'Arrival',
      year: 2016,
    }),
  ])
  const user = userEvent.setup()
  const { container } = renderApp(shell())

  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  const search = screen.getByRole('combobox', { name: 'Search' })
  expect(search).toHaveFocus()
  await user.type(search, 'ar')

  // The host does the searching; both media kinds come back from one read.
  // Awaited on the row rather than the list: the keystrokes are debounced.
  expect(await screen.findByText('Babylon 5 (1993)')).toBeInTheDocument()
  const list = screen.getByRole('listbox')
  expect(within(list).getByText('Arrival (2016)')).toBeInTheDocument()

  await expectNoAccessibilityViolations(container)

  await user.keyboard('{ArrowDown}{Enter}')
  expect(navigate).toHaveBeenCalledWith(
    expect.objectContaining({
      params: { key: 'arrival', owner: 'movie' },
      to: '/library/$owner/$key',
    }),
  )
})

test('the number of matches is announced, not only drawn', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubLibrary([libraryRow()])
  const user = userEvent.setup()
  renderApp(shell())

  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  const search = screen.getByRole('combobox', { name: 'Search' })
  await user.type(search, 'bab')

  await waitFor(() => {
    expect(screen.getByRole('status')).toHaveTextContent('1 match')
  })
})

test('a library the host cannot search says so instead of showing nothing', async () => {
  setMedia({ [wideLayoutQuery]: true })
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(Response.json({ detail: 'no' }, { status: 500 }))),
  )
  const user = userEvent.setup()
  renderApp(shell())

  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  const search = screen.getByRole('combobox', { name: 'Search' })
  await user.type(search, 'bab')

  const dialog = await screen.findByRole('dialog', { name: 'Search' })
  await waitFor(() => {
    expect(dialog).toHaveTextContent('The library could not be searched.')
  })
  expect(screen.getByRole('status')).toHaveTextContent('The library could not be searched.')
})

test('the slash key reaches the search from anywhere, and Escape gives focus back', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubLibrary([libraryRow()])
  const user = userEvent.setup()
  renderApp(
    <AppShell sections={fullModel} title="Library">
      <button type="button">a control on the page</button>
    </AppShell>,
  )

  const page = await screen.findByRole('button', { name: 'a control on the page' })
  page.focus()
  await user.keyboard('/')

  const search = screen.getByRole('combobox', { name: 'Search' })
  expect(search).toHaveFocus()
  // The slash opened the palette rather than being typed into it.
  expect(search).toHaveValue('')

  await user.type(search, 'bab')
  await screen.findByRole('listbox')
  await user.keyboard('{Escape}')
  await waitFor(() => {
    expect(screen.queryByRole('dialog', { name: 'Search' })).not.toBeInTheDocument()
  })
  expect(page).toHaveFocus()
})

test('a slash typed into the search box is a slash, not a shortcut', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubLibrary([])
  const user = userEvent.setup()
  renderApp(shell())

  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  const search = screen.getByRole('combobox', { name: 'Search' })
  await user.type(search, 'a/b')
  expect(search).toHaveValue('a/b')
})

test('the top bar leads with search after the navigation, and the page comes last', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubLibrary([])
  renderApp(
    <AppShell sections={fullModel} title="Library">
      <button type="button">a control on the page</button>
    </AppShell>,
  )

  await screen.findByRole('navigation', { name: 'Sections' })
  // Search is a global thing, in the top bar over the content column.
  const banner = screen.getByRole('banner')
  const trigger = within(banner).getByRole('button', { name: /^Search/ })
  expect(trigger).toBeInTheDocument()
  expect(within(screen.getByRole('complementary')).queryByTestId('shell-search')).toBeNull()
  const order = [...document.querySelectorAll('a[href], button, input, [tabindex="0"], main')]
  const brand = order.findIndex((node) => node.textContent === 'Solarr')
  const search = order.indexOf(trigger)
  const nav = order.findIndex((node) => node.textContent === 'Library')
  const page = order.findIndex((node) => node.textContent === 'a control on the page')

  // Skip, brand, navigation, the bar, the page.
  expect(brand).toBeGreaterThan(0)
  expect(nav).toBeGreaterThan(brand)
  expect(search).toBeGreaterThan(nav)
  expect(page).toBeGreaterThan(search)
})

test('the page names itself once, in the content, not in the top bar', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const { unmount } = renderApp(
    <AppShell sections={fullModel} title="Downloads">
      <p>page content</p>
    </AppShell>,
  )

  const heading = await screen.findByRole('heading', { level: 1, name: 'Downloads' })
  expect(screen.getAllByRole('heading', { level: 1 })).toEqual([heading])
  expect(screen.getByRole('main')).toContainElement(heading)
  expect(within(screen.getByRole('banner')).queryByRole('heading')).toBeNull()
  // The heading opens the content, before anything the page renders.
  expect(
    heading.compareDocumentPosition(screen.getByText('page content')) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy()
  unmount()

  // A page's primary actions sit beside that heading, not in its first panel.
  const formatsPage = renderApp(
    <AppShell sections={fullModel} title="Custom formats">
      <PageActions>
        <button type="button">Create a format</button>
      </PageActions>
      <section aria-label="Formats list" />
    </AppShell>,
  )
  const formats = await screen.findByRole('heading', { level: 1, name: 'Custom formats' })
  const create = await screen.findByRole('button', { name: 'Create a format' })
  expect(create.parentElement?.parentElement).toBe(formats.parentElement)
  expect(screen.getByRole('region', { name: 'Formats list' })).not.toContainElement(create)
  formatsPage.unmount()

  // A title page draws its own h1 beside its poster; the shell adds none.
  renderApp(
    <AppShell headingInPage sections={fullModel} title="Library entry">
      <p>page content</p>
    </AppShell>,
  )
  await screen.findByText('page content')
  expect(screen.queryByRole('heading', { level: 1 })).toBeNull()
})

test('the shell reads nothing until someone actually types', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const fetched = vi.fn(() =>
    Promise.resolve(Response.json({ items: [], page: 1, page_size: 6, pages: 1, total: 0 })),
  )
  vi.stubGlobal('fetch', fetched)
  const user = userEvent.setup()

  renderApp(shell())
  const trigger = await screen.findByRole('button', { name: /^Search/ })

  // A search trigger on every route must not cost a library read on every route,
  // and opening the palette empty only lists Quick jump locally.
  expect(fetched).not.toHaveBeenCalled()
  await user.click(trigger)
  expect(screen.getByRole('group', { name: 'Quick jump' })).toBeInTheDocument()
  expect(fetched).not.toHaveBeenCalled()
})

test('the wide sidebar folds to icons that keep their names, and remembers it', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const user = userEvent.setup()
  const { container, unmount } = renderApp(shell(), { initialPath: '/library' })

  await user.click(await screen.findByRole('button', { name: 'Collapse sidebar' }))

  const nav = screen.getByRole('navigation', { name: 'Sections' })
  const library = within(nav).getByRole('link', { name: 'Library' })
  expect(library).toHaveAttribute('href', '/library')
  // The label is still the link's name, only no longer drawn beside the icon.
  expect(within(library).getByText('Library')).toHaveClass('sr-only')
  expect(library.className).toContain('bg-surface-selected')
  expect(localStorage.getItem(sidebarStorageKey)).toBe('collapsed')
  await expectNoAccessibilityViolations(container)

  unmount()
  renderApp(shell())
  const expand = await screen.findByRole('button', { name: 'Expand sidebar' })
  // Search lives in the top bar, so folding the sidebar does not touch it.
  expect(screen.getByRole('button', { name: /^Search/ })).toBeInTheDocument()

  await user.click(expand)
  expect(
    within(screen.getByRole('navigation', { name: 'Sections' })).getByText('Library'),
  ).not.toHaveClass('sr-only')
  expect(localStorage.getItem(sidebarStorageKey)).toBe('expanded')
})

test('the unfolded sidebar lists Settings’ six groups beneath it on settings pages only', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const { container, unmount } = renderApp(shell(), { initialPath: '/settings/formats' })

  const nav = await screen.findByRole('navigation', { name: 'Sections' })
  const groups = within(nav).getByRole('list', { name: 'Settings groups' })
  // Each group opens its first section; the sections are the page's row.
  expect(
    within(groups)
      .getAllByRole('link')
      .map((link) => [link.textContent, link.getAttribute('href')]),
  ).toEqual([
    ['Media', '/settings/media-management'],
    ['Acquisition', '/settings/indexers'],
    ['Quality', '/settings/profiles'],
    ['Household', '/settings/requests'],
    ['Integrations', '/settings/media-servers'],
    ['General', '/settings/general'],
  ])
  // Current on every section of its group, not only the one it opens.
  expect(within(groups).getByRole('link', { name: 'Quality' })).toHaveAttribute(
    'aria-current',
    'page',
  )
  expect(within(groups).getByRole('link', { name: 'Media' })).not.toHaveAttribute('aria-current')
  expect(within(nav).queryByRole('link', { name: 'Custom formats' })).toBeNull()
  // Only the group is the current page; Settings above it is placed, not filled.
  const settings = within(nav).getByRole('link', { name: 'Settings' })
  expect(settings).not.toHaveAttribute('aria-current')
  expect(settings).not.toHaveClass('bg-surface-selected')
  await expectNoAccessibilityViolations(container)
  unmount()

  // On the index the groups are listed and none of them is current.
  const index = renderApp(shell(), { initialPath: '/settings' })
  const onIndex = await screen.findByRole('list', { name: 'Settings groups' })
  for (const link of within(onIndex).getAllByRole('link'))
    expect(link).not.toHaveAttribute('aria-current')
  expect(screen.getByRole('link', { name: 'Settings' })).toHaveAttribute('aria-current', 'page')
  index.unmount()

  // Anywhere else Settings is one entry, as Sonarr's and Radarr's sidebars are.
  renderApp(shell(), { initialPath: '/library' })
  const elsewhere = await screen.findByRole('navigation', { name: 'Sections' })
  expect(within(elsewhere).getAllByRole('list')).toHaveLength(1)
  expect(within(elsewhere).queryByRole('link', { name: 'Quality' })).toBeNull()
})

test('the sidebar’s settings groups leave out what the role may not open', async () => {
  setMedia({ [wideLayoutQuery]: true })
  renderApp(shell(), { initialPath: '/settings/tags', session: sessionFor('editor') })

  const groups = await screen.findByRole('list', { name: 'Settings groups' })
  // Media holds Tags for an editor, and opens its first section.
  expect(within(groups).getByRole('link', { name: 'Media' })).toHaveAttribute(
    'href',
    '/settings/media-management',
  )
  expect(within(groups).getByRole('link', { name: 'Media' })).toHaveAttribute(
    'aria-current',
    'page',
  )
  expect(screen.queryByRole('link', { name: 'Household' })).toBeNull()
  expect(screen.queryByRole('link', { name: 'Users' })).toBeNull()
  expect(screen.queryByRole('link', { name: 'General' })).toBeNull()
})

test('a settings page is headed by its group, and its tab bar adds the index only when folded', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const Layout = SettingsRoute.options.component
  if (Layout === undefined) throw new Error('the settings route lost its layout')
  const user = userEvent.setup()
  renderApp(
    <AppShell sections={fullModel} title="Quality profiles">
      <Layout />
      <TabTitle />
    </AppShell>,
    { initialPath: '/settings/profiles' },
  )

  // Unfolded, the sidebar names the groups and the row holds only siblings.
  expect(await screen.findByRole('list', { name: 'Settings groups' })).toBeInTheDocument()
  const row = screen.getByRole('navigation', { name: 'Configuration sections' })
  expect(
    within(row)
      .getAllByRole('link')
      .map((link) => link.textContent),
  ).toEqual(['Quality profiles', 'Custom formats', 'Quality sizes'])
  // The harness draws the shell's fixed title beside the one the page states;
  // the layout itself adds no heading.
  expect(screen.getAllByRole('heading', { level: 1 }).map((one) => one.textContent)).toEqual([
    'Quality',
    'Quality profiles',
  ])
  // The heading is the group; the browser tab, with no tab bar, names both.
  expect(screen.getByTestId('tab-title')).toHaveTextContent('Quality profiles · Quality')

  // Folded to icons the sidebar has no room for groups, so the row leads back.
  await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
  const folded = await screen.findByRole('link', { name: 'All settings' })
  expect(folded).toHaveAttribute('href', '/settings')
  const sidebar = screen.getByRole('navigation', { name: 'Sections' })
  expect(within(sidebar).getAllByRole('list')).toHaveLength(1)
  expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(2)
})

test('below the shell breakpoint the Sections menu lists Settings’ groups too', async () => {
  setMedia({ [wideLayoutQuery]: false })
  const Layout = SettingsRoute.options.component
  if (Layout === undefined) throw new Error('the settings route lost its layout')
  const user = userEvent.setup()
  renderApp(
    <AppShell sections={fullModel} title="Quality profiles">
      <Layout />
    </AppShell>,
    { initialPath: '/settings/profiles' },
  )

  // The menu is closed most of the time, so the row leads back to the index.
  const row = await screen.findByRole('navigation', { name: 'Configuration sections' })
  expect(within(row).getByRole('link', { name: 'All settings' })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Sections' }))
  const menu = await screen.findByRole('dialog')
  expect(within(menu).getByRole('list', { name: 'Settings groups' })).toBeInTheDocument()
})

test('a folded nav icon names its section in a tooltip on keyboard focus', async () => {
  setMedia({ [wideLayoutQuery]: true })
  localStorage.setItem(sidebarStorageKey, 'collapsed')
  const user = userEvent.setup()
  renderApp(shell())

  await screen.findByRole('button', { name: 'Expand sidebar' })
  // Skip link, brand, sidebar toggle, then the first section.
  await user.tab()
  await user.tab()
  await user.tab()
  await user.tab()
  expect(screen.getByRole('link', { name: 'Library' })).toHaveFocus()
  expect(await screen.findByRole('tooltip')).toHaveTextContent('Library')
})

test('with the sidebar folded, search and its shortcut work as they do unfolded', async () => {
  setMedia({ [wideLayoutQuery]: true })
  localStorage.setItem(sidebarStorageKey, 'collapsed')
  stubLibrary([libraryRow()])
  const user = userEvent.setup()
  renderApp(
    <AppShell sections={fullModel} title="Library">
      <button type="button">a control on the page</button>
    </AppShell>,
  )

  const page = await screen.findByRole('button', { name: 'a control on the page' })
  const trigger = within(screen.getByRole('banner')).getByRole('button', { name: /^Search/ })
  expect(trigger).toHaveAttribute('aria-keyshortcuts', 'Control+K Meta+K /')
  expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeInTheDocument()
  page.focus()
  await user.keyboard('/')
  const search = screen.getByRole('combobox', { name: 'Search' })
  expect(search).toHaveFocus()
  expect(search).toHaveValue('')

  await user.type(search, 'bab')
  expect(await screen.findByText('Babylon 5 (1993)')).toBeInTheDocument()
  await user.keyboard('{Escape}')
  // Searching no longer unfolds the sidebar.
  expect(await screen.findByRole('button', { name: 'Expand sidebar' })).toBeInTheDocument()
  expect(localStorage.getItem(sidebarStorageKey)).toBe('collapsed')
})

test('on a phone the bar offers search as an icon that opens the palette, focused', async () => {
  setMedia({ [wideLayoutQuery]: false })
  stubLibrary([libraryRow()])
  const user = userEvent.setup()
  const { container } = renderApp(
    <AppShell sections={fullModel} title="Library">
      <button type="button">a control on the page</button>
    </AppShell>,
  )

  const banner = await screen.findByRole('banner')
  // Menu, logo, then search: the palette waits for the icon.
  const menu = within(banner).getByRole('button', { name: 'Sections' })
  const logo = within(banner).getByRole('link', { name: 'Solarr home' })
  const open = within(banner).getByRole('button', { name: /^Search/ })
  const before = (first: Node, second: Node) =>
    (first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0
  expect(before(menu, logo)).toBe(true)
  expect(before(logo, open)).toBe(true)
  expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull()

  expect(open).toHaveAttribute('aria-expanded', 'false')
  await user.click(open)
  const search = screen.getByRole('combobox', { name: 'Search' })
  expect(search).toHaveFocus()
  expect(open).toHaveAttribute('aria-expanded', 'true')
  await expectNoAccessibilityViolations(container)

  // Choosing a match navigates and puts the palette away again.
  await user.type(search, 'bab')
  await screen.findByText('Babylon 5 (1993)')
  await user.keyboard('{Enter}')
  expect(navigate).toHaveBeenCalledWith(
    expect.objectContaining({ params: { key: 'babylon-5', owner: 'tv' } }),
  )
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull())

  // The shortcut reaches it on a phone too.
  const pageControl = screen.getByRole('button', { name: 'a control on the page' })
  pageControl.focus()
  await user.keyboard('/')
  expect(await screen.findByRole('combobox', { name: 'Search' })).toHaveFocus()
})

test('the command palette is put away by Escape and a new page', async () => {
  setMedia({ [wideLayoutQuery]: false })
  stubLibrary([])
  const user = userEvent.setup()
  renderApp(
    <AppShell sections={fullModel} title="Library">
      <Link to="/settings">another page</Link>
    </AppShell>,
    { initialPath: '/library' },
  )

  const open = await screen.findByRole('button', { name: /^Search/ })
  await user.click(open)
  const search = screen.getByRole('combobox', { name: 'Search' })
  // Said, not only drawn: the field announces its shortcuts.
  expect(search).toHaveAccessibleDescription('Press / or Ctrl+K to search from anywhere.')
  expect(screen.getByText('Press / or Ctrl+K to search from anywhere.')).toHaveClass('sr-only')
  await user.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull())
  expect(open).toHaveFocus()
  expect(open).toHaveAttribute('aria-expanded', 'false')

  await user.click(open)
  await user.keyboard('{Escape}')
  await user.click(screen.getByRole('link', { name: 'another page' }))
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull())
})

test('the slash and Ctrl+K are not shortcuts while another dialog is open', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubLibrary([])
  const user = userEvent.setup()
  renderApp(
    <AppShell sections={fullModel} title="Library">
      <div aria-label="Edit" aria-modal="true" role="dialog">
        <button type="button">a control in the dialog</button>
      </div>
    </AppShell>,
  )

  await screen.findByRole('button', { name: /^Search/ })
  const inDialog = screen.getByRole('button', { name: 'a control in the dialog' })
  inDialog.focus()
  await user.keyboard('/')
  expect(inDialog).toHaveFocus()
  await user.keyboard('{Control>}k{/Control}')
  expect(inDialog).toHaveFocus()
  expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull()
})

test('the slash is not a shortcut mid-composition or once a control handled it', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubLibrary([])
  renderApp(
    <AppShell sections={fullModel} title="Library">
      <button
        onKeyDown={(event) => {
          if (event.key === '/') event.preventDefault()
        }}
        type="button"
      >
        a control that uses the slash
      </button>
    </AppShell>,
  )

  await screen.findByRole('button', { name: /^Search/ })
  const handled = screen.getByRole('button', { name: 'a control that uses the slash' })
  handled.focus()
  fireEvent.keyDown(handled, { key: '/' })
  expect(handled).toHaveFocus()
  fireEvent.keyDown(document.body, { isComposing: true, key: '/' })
  expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull()
})

test('Ctrl+K opens the command palette even from a text input and toggles it closed', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubLibrary([])
  const user = userEvent.setup()
  renderApp(
    <AppShell sections={fullModel} title="Library">
      <input aria-label="Page filter" type="text" />
    </AppShell>,
  )

  const input = await screen.findByRole('textbox', { name: 'Page filter' })
  input.focus()
  await user.keyboard('/')
  expect(input).toHaveValue('/')
  expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull()

  await user.keyboard('{Control>}k{/Control}')
  expect(await screen.findByRole('combobox', { name: 'Search' })).toHaveFocus()

  await user.keyboard('{Control>}k{/Control}')
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull())
})

test('the command palette filters pages and Settings sections according to permissions', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubLibrary([])
  const user = userEvent.setup()
  const first = renderApp(shell())

  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  const search = screen.getByRole('combobox', { name: 'Search' })
  await user.type(search, 'naming')

  const option = await screen.findByRole('option', { name: /Media management/ })
  expect(option).toBeInTheDocument()
  await user.keyboard('{Enter}')
  expect(navigate).toHaveBeenCalledWith(
    expect.objectContaining({ to: '/settings/media-management' }),
  )
  first.unmount()

  navigate.mockClear()
  const acronym = renderApp(shell())
  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  await user.type(screen.getByRole('combobox', { name: 'Search' }), 'mm')
  expect(await screen.findByRole('option', { name: /Media management/ })).toBeInTheDocument()
  await user.keyboard('{Enter}')
  expect(navigate).toHaveBeenCalledWith(
    expect.objectContaining({ to: '/settings/media-management' }),
  )
  acronym.unmount()

  navigate.mockClear()
  const queueAlias = renderApp(shell())
  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  const queueSearch = screen.getByRole('combobox', { name: 'Search' })
  await user.type(queueSearch, 'downloads')
  expect(await screen.findByRole('option', { name: 'Downloads' })).toBeInTheDocument()
  await user.clear(queueSearch)
  await user.type(queueSearch, 'activity')
  expect(await screen.findByRole('option', { name: 'Downloads' })).toBeInTheDocument()
  await user.keyboard('{Enter}')
  expect(navigate).toHaveBeenCalledWith(expect.objectContaining({ to: '/queue' }))

  navigate.mockClear()
  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  const subpageSearch = screen.getByRole('combobox', { name: 'Search' })
  await user.type(subpageSearch, 'unused')
  expect(await screen.findByRole('option', { name: 'Unused downloads' })).toBeInTheDocument()
  await user.keyboard('{Enter}')
  expect(navigate).toHaveBeenCalledWith(expect.objectContaining({ to: '/unused-downloads' }))

  navigate.mockClear()
  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  await user.type(screen.getByRole('combobox', { name: 'Search' }), 'dark mode')
  expect(await screen.findByRole('option', { name: 'Preferences' })).toBeInTheDocument()
  await user.keyboard('{Enter}')
  expect(navigate).toHaveBeenCalledWith(expect.objectContaining({ to: '/preferences' }))

  navigate.mockClear()
  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  await user.type(screen.getByRole('combobox', { name: 'Search' }), 'logs')
  expect(await screen.findByRole('option', { name: 'System events' })).toBeInTheDocument()
  await user.keyboard('{Enter}')
  expect(navigate).toHaveBeenCalledWith(expect.objectContaining({ to: '/system/events' }))
  queueAlias.unmount()

  renderApp(shell(), { session: sessionFor('viewer') })
  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  await user.type(screen.getByRole('combobox', { name: 'Search' }), 'naming')
  await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('0 matches'))
  expect(screen.queryByRole('option', { name: /Media management/ })).toBeNull()
})

test('pages and settings stay above delayed library matches when both match', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubLibrary([
    libraryRow({
      key: 'walle',
      kind: 'movie',
      owner: 'movie',
      title: 'WALL·E',
      year: 2008,
    }),
  ])
  const user = userEvent.setup()
  renderApp(shell())

  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  await user.type(screen.getByRole('combobox', { name: 'Search' }), 'wa')

  const pagesGroup = await screen.findByRole('group', { name: 'Pages & Settings' })
  const libraryGroup = await screen.findByRole('group', { name: 'In your library' })
  expect(within(pagesGroup).getByRole('option', { name: 'Wanted' })).toBeInTheDocument()
  expect(within(libraryGroup).getByRole('option', { name: /WALL·E/ })).toBeInTheDocument()

  const options = screen.getAllByRole('option')
  expect(options[0]).toHaveTextContent('Wanted')
  expect(options[1]).toHaveTextContent('WALL·E')

  await user.keyboard('{Enter}')
  expect(navigate).toHaveBeenCalledWith(expect.objectContaining({ to: '/wanted' }))
})

test('metadata matches appear inline for editors and open the Add modal over the current page', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const fetchMock = stubLibrary(
    [],
    [
      metadataCandidate({
        held: { key: 'owned-film', owner: 'movie' },
        id: '1',
        title: 'Owned Film',
      }),
      metadataCandidate({ id: '438631', title: 'Dune', year: 2021 }),
    ],
  )
  const user = userEvent.setup()
  const { container, unmount } = renderApp(shell())

  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  await user.type(screen.getByRole('combobox', { name: 'Search' }), 'du')

  const addGroup = await screen.findByRole('group', { name: 'Add to library' })
  expect(within(addGroup).getByRole('option', { name: /Dune \(2021\)/ })).toBeInTheDocument()
  expect(within(addGroup).queryByRole('option', { name: /Owned Film/ })).toBeNull()
  const seeAll = within(addGroup).getByRole('option', {
    name: 'See all results in Discover for “du”',
  })
  expect(seeAll).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await user.click(seeAll)
  expect(navigate).toHaveBeenCalledWith({
    search: { kind: undefined, query: 'du' },
    to: '/discover',
  })
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull())

  navigate.mockClear()
  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  await user.type(screen.getByRole('combobox', { name: 'Search' }), 'du')
  const reopenedAddGroup = await screen.findByRole('group', { name: 'Add to library' })
  await user.click(within(reopenedAddGroup).getByRole('option', { name: /Dune \(2021\)/ }))
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull())
  const addDialog = await screen.findByRole('dialog', { name: 'Add Dune (2021)' })
  expect(within(addDialog).getByText('Paul Atreides arrives on Arrakis.')).toBeInTheDocument()
  const submit = await within(addDialog).findByRole('button', { name: 'Add to library' })
  await expectNoAccessibilityViolations(container)
  await user.click(submit)
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Add Dune (2021)' })).toBeNull())
  expect(navigate).toHaveBeenCalledWith(
    expect.objectContaining({
      params: { key: 'dune', owner: 'movie' },
      to: '/library/$owner/$key',
    }),
  )
  expect(await screen.findByText('Added Dune (2021).')).toBeInTheDocument()
  unmount()

  fetchMock.mockClear()
  renderApp(shell(), { session: sessionFor('viewer') })
  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  await user.type(screen.getByRole('combobox', { name: 'Search' }), 'du')
  await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('0 matches'))
  expect(screen.queryByRole('group', { name: 'Add to library' })).toBeNull()
  expect(
    fetchMock.mock.calls.some(([input]) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
      return url.includes('/api/v1/metadata/search')
    }),
  ).toBe(false)
})

test('a phone has no way back in its top bar: it goes back by itself', async () => {
  setMedia({ [wideLayoutQuery]: false })
  renderApp(<AppShell back="library" headingInPage sections={fullModel} title="Babylon 5" />)
  await screen.findByRole('button', { name: 'Sections' })
  expect(screen.queryByRole('link', { name: 'Back to the library' })).not.toBeInTheDocument()
})

test('a title page leads back to the library from the top bar, as Back when opened from it', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const user = userEvent.setup()
  renderApp(
    <AppShell back="library" headingInPage sections={fullModel} title="Babylon 5 (1993)">
      <Link
        params={{ key: 'babylon-5', owner: 'tv' }}
        state={{ fromLibrary: true }}
        to="/library/$owner/$key"
      >
        open the title
      </Link>
    </AppShell>,
    { initialPath: '/history' },
  )

  const banner = await screen.findByRole('banner')
  const back = within(banner).getByRole('link', { name: 'Back to the library' })
  // The visible word is the place it leads to.
  expect(back).toHaveTextContent('Library')
  expect(new URL(back.getAttribute('href') ?? '', 'http://solarr.invalid').pathname).toBe(
    '/library',
  )
  const nav = screen.getByRole('navigation', { name: 'Sections' })
  // History sits under Activity, current while History is open.
  const history = within(nav).getByRole('link', { name: 'Activity' })

  // Arrived from the library's own link, the way back is the browser's Back:
  // it returns to the entry before, here History, rather than a fresh Library.
  await user.click(screen.getByRole('link', { name: 'open the title' }))
  await waitFor(() => expect(history).not.toHaveAttribute('aria-current'))
  await user.click(back)
  await waitFor(() => expect(history).toHaveAttribute('aria-current', 'page'))
})

test('the brand leads home from the sidebar, named for what it does', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const user = userEvent.setup()
  renderApp(shell(), { initialPath: '/queue' })

  const home = await screen.findByRole('link', { name: 'Solarr' })
  // The Library itself, where `/` would only redirect, with the same defaults.
  expect(new URL(home.getAttribute('href') ?? '', 'http://solarr.invalid').pathname).toBe(
    '/library',
  )
  // Beside the visible name the mark is decoration, not a second "Solarr".
  expect(within(home).queryByRole('img')).toBeNull()
  expect(home.querySelector('svg[data-mark]')).toHaveAttribute('aria-hidden', 'true')
  expect(within(home).getByText('Solarr')).toBeVisible()

  const nav = screen.getByRole('navigation', { name: 'Sections' })
  const library = within(nav).getByRole('link', { name: 'Library' })
  expect(within(nav).getByRole('link', { name: 'Activity' })).toHaveAttribute(
    'aria-current',
    'page',
  )
  await user.click(home)
  await waitFor(() => expect(library).toHaveAttribute('aria-current', 'page'))
  expect(within(nav).getByRole('link', { name: 'Activity' })).not.toHaveAttribute('aria-current')
})

test.each(['/queue', '/history?state=failed', '/blocklist'])(
  'Downloads, History and Blocklist are one Activity entry, current on %s',
  async (initialPath) => {
    // Grouped as Sonarr and Radarr group them, so the sidebar offers
    // one way in and keeps it marked on whichever of the three is open.
    setMedia({ [wideLayoutQuery]: true })
    renderApp(shell(), { initialPath })

    const nav = await screen.findByRole('navigation', { name: 'Sections' })
    const activity = within(nav).getByRole('link', { name: 'Activity' })
    expect(activity).toHaveAttribute('aria-current', 'page')
    expect(new URL(activity.getAttribute('href') ?? '', 'http://solarr.invalid').pathname).toBe(
      '/queue',
    )
    for (const name of ['Downloads', 'History', 'Blocklist']) {
      expect(within(nav).queryByRole('link', { name })).not.toBeInTheDocument()
    }
    expect(
      within(nav)
        .getAllByRole('link')
        .filter((link) => link.hasAttribute('aria-current')),
    ).toHaveLength(1)
  },
)

test('the Activity entry is not current on a page outside it', async () => {
  setMedia({ [wideLayoutQuery]: true })
  renderApp(shell(), { initialPath: '/library' })

  const nav = await screen.findByRole('navigation', { name: 'Sections' })
  expect(within(nav).getByRole('link', { name: 'Activity' })).not.toHaveAttribute('aria-current')
})

test('the brand leads to the start page the reader chose', async () => {
  setMedia({ [wideLayoutQuery]: true })
  renderApp(shell(), {
    initialPath: '/queue',
    session: { ...sessionFor('viewer'), preferences: { libraryLayout: null, startPage: 'wanted' } },
  })

  const home = await screen.findByRole('link', { name: 'Solarr' })
  expect(new URL(home.getAttribute('href') ?? '', 'http://solarr.invalid').pathname).toBe('/wanted')
})

test('the AppShell brand stays on Library when start page is Discover or Automatic after setup', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const explicit = renderApp(shell(), {
    initialPath: '/queue',
    session: {
      ...sessionFor('admin'),
      preferences: { libraryLayout: null, startPage: 'discover' },
      requestsEnabled: true,
      setupComplete: true,
    },
  })
  const explicitBrand = await screen.findByRole('link', { name: 'Solarr' })
  expect(new URL(explicitBrand.getAttribute('href') ?? '', 'http://solarr.invalid').pathname).toBe(
    '/library',
  )
  explicit.unmount()

  renderApp(shell(), {
    initialPath: '/queue',
    session: {
      ...sessionFor('admin'),
      preferences: { libraryLayout: null, startPage: null },
      requestsEnabled: false,
      setupComplete: true,
    },
  })
  const automaticBrand = await screen.findByRole('link', { name: 'Solarr' })
  expect(new URL(automaticBrand.getAttribute('href') ?? '', 'http://solarr.invalid').pathname).toBe(
    '/library',
  )
})

test('Discover footer switch renders in expanded sidebar, folded rail tooltip, and mobile drawer for discover.browse', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const user = userEvent.setup()
  const expanded = renderApp(shell(), {
    initialPath: '/library',
    session: sessionFor('viewer'),
  })
  const sidebar = await screen.findByRole('complementary', { name: 'Sections' })
  const discover = within(sidebar).getByRole('link', { name: 'Discover' })
  expect(discover).toHaveAttribute('href', '/discover')
  expect(
    within(within(sidebar).getByRole('navigation', { name: 'Sections' })).queryByRole('link', {
      name: 'Discover',
    }),
  ).toBeNull()
  expanded.unmount()

  localStorage.setItem(sidebarStorageKey, 'collapsed')
  const folded = renderApp(shell(), {
    initialPath: '/library',
    session: sessionFor('viewer'),
  })
  const foldedDiscover = await screen.findByRole('link', { name: 'Discover' })
  expect(within(foldedDiscover).getByText('Discover')).toHaveClass('sr-only')
  const foldedSidebar = screen.getByRole('complementary', { name: 'Sections' })
  const previous = within(foldedSidebar).getByRole('link', { name: 'Component states' })
  previous.focus()
  await user.tab()
  expect(foldedDiscover).toHaveFocus()
  await waitFor(async () => {
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Discover')
  })
  folded.unmount()
  localStorage.clear()

  setMedia({ [wideLayoutQuery]: false })
  const mobile = renderApp(shell(), {
    initialPath: '/library',
    session: sessionFor('admin'),
  })
  await user.click(await screen.findByRole('button', { name: 'Sections' }))
  const drawer = await screen.findByRole('dialog', { name: 'Sections' })
  expect(within(drawer).getByRole('link', { name: 'Discover' })).toHaveAttribute(
    'href',
    '/discover',
  )
  mobile.unmount()

  setMedia({ [wideLayoutQuery]: true })
  const withoutDiscover = {
    ...sessionFor('viewer'),
    permissions: ['library.read'] as const,
  }
  renderApp(shell(), { initialPath: '/library', session: withoutDiscover })
  const restrictedSidebar = await screen.findByRole('complementary', { name: 'Sections' })
  expect(within(restrictedSidebar).queryByRole('link', { name: 'Discover' })).toBeNull()
})

test('in the folded rail the mark alone names the way home, by keyboard too', async () => {
  setMedia({ [wideLayoutQuery]: true })
  localStorage.setItem(sidebarStorageKey, 'collapsed')
  const user = userEvent.setup()
  const { container } = renderApp(shell(), { initialPath: '/queue' })

  await screen.findByRole('button', { name: 'Expand sidebar' })
  const home = screen.getByRole('link', { name: 'Solarr home' })
  expect(within(home).getByRole('img', { name: 'Solarr home' })).toBeInTheDocument()
  expect(within(home).queryByText('Solarr')).toBeNull()

  await user.tab()
  await user.tab()
  expect(home).toHaveFocus()
  expect(await screen.findByRole('tooltip')).toHaveTextContent('Solarr home')
  await user.keyboard('{Enter}')
  const nav = screen.getByRole('navigation', { name: 'Sections' })
  await waitFor(() =>
    expect(within(nav).getByRole('link', { name: 'Library' })).toHaveAttribute(
      'aria-current',
      'page',
    ),
  )
  await expectNoAccessibilityViolations(container)
})

test('the drawer brand leads home and closes the drawer behind it', async () => {
  setMedia({ [wideLayoutQuery]: false })
  const user = userEvent.setup()
  renderApp(shell(), { initialPath: '/queue' })

  await user.click(await screen.findByRole('button', { name: 'Sections' }))
  const drawer = await screen.findByRole('dialog', { name: 'Sections' })
  await user.click(within(drawer).getByRole('link', { name: 'Solarr' }))
  await waitFor(() =>
    expect(screen.queryByRole('dialog', { name: 'Sections' })).not.toBeInTheDocument(),
  )
  await user.click(screen.getByRole('button', { name: 'Sections' }))
  const reopened = await screen.findByRole('dialog', { name: 'Sections' })
  expect(within(reopened).getByRole('link', { name: 'Library' })).toHaveAttribute(
    'aria-current',
    'page',
  )
})

test('the fold choice never reaches the narrow drawer', async () => {
  setMedia({ [wideLayoutQuery]: false })
  localStorage.setItem(sidebarStorageKey, 'collapsed')
  const user = userEvent.setup()
  renderApp(shell())

  await user.click(await screen.findByRole('button', { name: 'Sections' }))
  const drawer = await screen.findByRole('dialog', { name: 'Sections' })
  expect(
    within(within(drawer).getByRole('link', { name: 'Library' })).getByText('Library'),
  ).not.toHaveClass('sr-only')
  expect(screen.queryByRole('button', { name: /sidebar/ })).not.toBeInTheDocument()
})

test('the sign-in frame offers identity, the form and appearance, and nothing that needs a session', async () => {
  const { container } = renderApp(
    <SignInFrame title="Connect">
      <form aria-label="Connect form" />
    </SignInFrame>,
  )

  expect(await screen.findByRole('heading', { level: 1, name: 'Connect' })).toBeInTheDocument()
  expect(screen.getByRole('main')).toContainElement(
    screen.getByRole('form', { name: 'Connect form' }),
  )
  expect(screen.getByText('Solarr')).toBeVisible()
  // Before a session, home would only lead back here: the brand is not a link.
  expect(screen.queryByRole('link', { name: /^Solarr/ })).toBeNull()
  expect(document.querySelector('svg[data-mark]')).toHaveAttribute('aria-hidden', 'true')
  expect(screen.getByRole('region', { name: 'Appearance' })).toBeInTheDocument()
  // Everything here would only lead back to this screen.
  expect(screen.queryByRole('navigation')).toBeNull()
  expect(screen.queryByRole('combobox')).toBeNull()
  await expectNoAccessibilityViolations(container)
})

test('a section the role cannot use is not offered, and the header says who is signed in', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const viewer = sessionFor('viewer', 'vera')
  renderApp(
    <AppShell
      account={viewer.user}
      sections={permittedSections(fullModel, viewer.permissions)}
      title="Library"
    >
      <p>page content</p>
    </AppShell>,
    { initialPath: '/library', session: viewer },
  )

  const nav = await screen.findByRole('navigation', { name: 'Sections' })
  expect(within(nav).getByRole('link', { name: 'Library' })).toBeInTheDocument()
  expect(within(nav).getByRole('link', { name: 'Activity' })).toBeInTheDocument()
  for (const name of ['Add', 'Import', 'Settings']) {
    expect(within(nav).queryByRole('link', { name })).not.toBeInTheDocument()
  }
  expect(screen.getByRole('button', { name: 'Account: vera, Viewer' })).toBeInTheDocument()
})

test('an editor is offered importing but not add or settings', () => {
  const editor = sessionFor('editor')
  const ids = permittedSections(fullModel, editor.permissions).map((section) => section.id)
  expect(ids).not.toContain('add')
  expect(ids).toContain('import')
  expect(ids).not.toContain('settings')
  expect(permittedSections(fullModel, sessionFor('admin').permissions)).toEqual(fullModel)
})

test('sidebar navigation omits Requests and Add and keeps the Discover footer switch', async () => {
  const sections = navigationSections()
  const adminIds = permittedSections(sections, sessionFor('admin').permissions).map(
    (section) => section.id,
  )
  expect(adminIds).not.toContain('requests')
  expect(adminIds).not.toContain('add')
  expect(
    permittedSections(sections, sessionFor('editor').permissions).map((section) => section.id),
  ).not.toContain('add')
  expect(
    permittedSections(sections, sessionFor('viewer').permissions).map((section) => section.id),
  ).not.toContain('requests')

  setMedia({ [wideLayoutQuery]: true })
  renderApp(
    <AppShell
      account={sessionFor('admin').user}
      sections={permittedSections(sections, sessionFor('admin').permissions)}
      title="Library"
    >
      <p>page content</p>
    </AppShell>,
    { initialPath: '/library', session: sessionFor('admin') },
  )
  const sidebar = await screen.findByRole('complementary', { name: 'Sections' })
  const nav = within(sidebar).getByRole('navigation', { name: 'Sections' })
  expect(within(nav).queryByRole('link', { name: 'Add' })).not.toBeInTheDocument()
  expect(within(sidebar).getByRole('link', { name: 'Discover' })).toHaveAttribute(
    'href',
    '/discover',
  )
})

function TabTitle() {
  return <output data-testid="tab-title">{usePageTabTitle()}</output>
}

test('the palette tells two recordings of a book apart by who reads them', async () => {
  setMedia({ [wideLayoutQuery]: true })
  const user = userEvent.setup()
  const recording = (id: string, narrator: string) =>
    metadataCandidate({ id, kind: 'audiobook', namespace: 'audible', narrators: [narrator] })
  stubLibrary([], [recording('com:A', 'Scott Brick'), recording('com:B', 'Simon Vance')])
  renderApp(shell())

  await user.click(await screen.findByRole('button', { name: /^Search/ }))
  await user.type(screen.getByRole('combobox', { name: 'Search' }), 'du')

  expect(await screen.findByRole('option', { name: /Read by Scott Brick/ })).toBeInTheDocument()
  expect(screen.getByRole('option', { name: /Read by Simon Vance/ })).toBeInTheDocument()
})

test('no two menu entries share an icon', () => {
  const icons = Object.values(sectionIcons).filter((name) => name !== 'settings')
  expect(new Set(icons).size).toBe(icons.length)
})
