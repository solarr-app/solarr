import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { InterfacePage } from './interface-page'

afterEach(() => vi.unstubAllGlobals())

function stubHost(
  answer: (body: unknown) => Response = (body) =>
    // The host answers the whole merged document.
    Response.json({
      ...(body as object),
      library: {
        default_layout: null,
        views: {
          list: { facts: null },
          poster: { facts: null, size: null },
          table: { columns: null },
        },
        ...(body as { library?: object }).library,
      },
      notices: { muted: [], ...(body as { notices?: object }).notices },
      version: 1,
    }),
) {
  const saved: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      if (path !== '/api/v1/session/preferences' || request.method !== 'PATCH')
        return Response.json({ detail: 'no route' }, { status: 404 })
      const body: unknown = await request.json()
      saved.push(body)
      return answer(body)
    }),
  )
  return saved
}

test('a session that is not an account has no preferences to change', async () => {
  stubHost()
  renderApp(<InterfacePage />, {
    session: { ...sessionFor('admin'), preferences: null, principal: 'api_key', user: null },
  })

  expect(await screen.findByText(/Preferences belong to an account/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Save' })).toBeNull()
})

test('each notice box saves only the muted set; failures are not offered', async () => {
  const saved = stubHost()
  const user = userEvent.setup()
  renderApp(<InterfacePage />, {
    session: { ...sessionFor('viewer'), preferences: { libraryLayout: 'list' } },
  })

  const grabbed = await screen.findByRole('checkbox', { name: 'A release is grabbed' })
  const imported = screen.getByRole('checkbox', { name: 'A release is imported' })
  expect(grabbed).toBeChecked()
  expect(screen.getByRole('group', { name: 'Activity notices' })).toHaveAccessibleDescription(
    /Failed downloads always show a notice/,
  )

  await user.click(grabbed)
  await waitFor(() => expect(grabbed).not.toBeChecked())
  await waitFor(() => expect(imported).toBeEnabled())
  await user.click(imported)
  await waitFor(() => expect(imported).not.toBeChecked())
  await waitFor(() => expect(grabbed).toBeEnabled())
  await user.click(grabbed)
  await waitFor(() => expect(grabbed).toBeChecked())

  // The layout is never sent: the boxes own only `notices.muted`.
  expect(saved).toEqual([
    { notices: { muted: ['grabbed'] } },
    { notices: { muted: ['grabbed', 'imported'] } },
    { notices: { muted: ['imported'] } },
  ])
  expect(screen.queryByRole('checkbox', { name: /fail/i })).toBeNull()
})

test('a notice box stays focusable while its write is out, and waits for it', async () => {
  // Disabled, the box just pressed lost keyboard focus to the page on every
  // press. Read-only keeps it where it is; a second press is not a second
  // write computed from a list that is about to change.
  let release: () => void = () => undefined
  const saved = stubHost()
  const answered = vi.mocked(fetch).getMockImplementation()
  vi.mocked(fetch).mockImplementation(async (request) => {
    await new Promise<void>((resolve) => {
      release = resolve
    })
    return answered?.(request as Request) ?? Response.error()
  })
  const user = userEvent.setup()
  renderApp(<InterfacePage />, {
    session: { ...sessionFor('viewer'), preferences: { libraryLayout: 'list' } },
  })

  const grabbed = await screen.findByRole('checkbox', { name: 'A release is grabbed' })
  grabbed.focus()
  await user.keyboard(' ')
  expect(grabbed).toBeEnabled()
  expect(grabbed).toHaveFocus()
  await user.keyboard(' ')
  act(() => release())
  await waitFor(() => expect(grabbed).not.toBeChecked())
  expect(saved).toEqual([{ notices: { muted: ['grabbed'] } }])
})

test('the start page offers Automatic, Discover, Library, Wanted, Calendar, Downloads and saves explicit choices', async () => {
  const saved = stubHost((body) =>
    Response.json({
      library: {
        default_layout: null,
        views: {
          list: { facts: null },
          poster: { facts: null, size: null },
          table: { columns: null },
        },
      },
      notices: { muted: [] },
      shell: { start_page: null, ...(body as { shell?: object }).shell },
      version: 2,
    }),
  )
  const user = userEvent.setup()
  const { container } = renderApp(<InterfacePage />, {
    session: { ...sessionFor('viewer'), preferences: { libraryLayout: null, startPage: null } },
  })

  const start = await screen.findByRole('button', { name: /Automatic\s*Start page/ })
  await user.click(start)
  const options = within(await screen.findByRole('listbox'))
    .getAllByRole('option')
    .map((option) => option.textContent)
  expect(options).toEqual(['Automatic', 'Discover', 'Library', 'Wanted', 'Calendar', 'Downloads'])

  await user.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'Library' }))
  await waitFor(() => expect(saved).toEqual([{ shell: { start_page: 'library' } }]))

  await user.click(await screen.findByRole('button', { name: /Library\s*Start page/ }))
  await user.click(
    within(await screen.findByRole('listbox')).getByRole('option', { name: 'Automatic' }),
  )
  await waitFor(() => expect(saved.at(-1)).toEqual({ shell: { start_page: null } }))

  await user.click(await screen.findByRole('button', { name: /Automatic\s*Start page/ }))
  await user.click(
    within(await screen.findByRole('listbox')).getByRole('option', { name: 'Calendar' }),
  )

  await waitFor(() => expect(saved.at(-1)).toEqual({ shell: { start_page: 'calendar' } }))
  expect(await screen.findByText('Preferences saved.')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('Discover is offered as a start page for discover.browse roles regardless of requestsEnabled', async () => {
  const saved = stubHost((body) =>
    Response.json({
      library: {
        default_layout: null,
        views: {
          list: { facts: null },
          poster: { facts: null, size: null },
          table: { columns: null },
        },
      },
      notices: { muted: [] },
      shell: { start_page: null, ...(body as { shell?: object }).shell },
      version: 2,
    }),
  )
  const user = userEvent.setup()

  const viewerOff = renderApp(<InterfacePage />, {
    session: {
      ...sessionFor('viewer'),
      preferences: { libraryLayout: null, startPage: null },
      requestsEnabled: false,
    },
  })
  await user.click(await screen.findByRole('button', { name: /Automatic\s*Start page/ }))
  await user.click(
    within(await screen.findByRole('listbox')).getByRole('option', { name: 'Discover' }),
  )
  await waitFor(() => expect(saved).toEqual([{ shell: { start_page: 'discover' } }]))
  viewerOff.unmount()

  // Role lacking discover.browse: Discover is hidden, and a stored 'discover' choice displays Library.
  const withoutDiscover = {
    ...sessionFor('viewer'),
    permissions: ['library.read'] as const,
    preferences: { libraryLayout: null, startPage: 'discover' as const },
    requestsEnabled: true,
  }
  renderApp(<InterfacePage />, { session: withoutDiscover })
  await user.click(await screen.findByRole('button', { name: /Library\s*Start page/ }))
  expect(
    within(await screen.findByRole('listbox')).queryByRole('option', { name: 'Discover' }),
  ).toBeNull()
})

test("the first day of the week saves at once, the language's own as the built-in one", async () => {
  const saved = stubHost((body) =>
    Response.json({
      display: { first_day_of_week: null, ...(body as { display?: object }).display },
      library: {
        default_layout: null,
        views: {
          list: { facts: null },
          poster: { facts: null, size: null },
          table: { columns: null },
        },
      },
      notices: { muted: [] },
      version: 1,
    }),
  )
  const user = userEvent.setup()
  renderApp(<InterfacePage />, {
    session: { ...sessionFor('viewer'), preferences: { libraryLayout: null } },
  })

  // English weeks open on Sunday, and the built-in option says so.
  const first = await screen.findByRole('button', {
    name: /As the language does \(Sunday\)\s*First day of the week/,
  })
  await user.click(first)
  await user.click(
    within(await screen.findByRole('listbox')).getByRole('option', { name: 'Monday' }),
  )

  await waitFor(() => expect(saved).toEqual([{ display: { first_day_of_week: 1 } }]))
})

test('a date style saves at once and the example below follows it', async () => {
  const saved = stubHost((body) =>
    Response.json({
      display: { date_style: null, ...(body as { display?: object }).display },
      library: {
        default_layout: null,
        views: {
          list: { facts: null },
          poster: { facts: null, size: null },
          table: { columns: null },
        },
      },
      notices: { muted: [] },
      version: 1,
    }),
  )
  const user = userEvent.setup()
  renderApp(<InterfacePage />, {
    session: { ...sessionFor('viewer'), preferences: { libraryLayout: null } },
  })
  const example = new Intl.DateTimeFormat('en', { dateStyle: 'short' }).format(new Date())

  await user.click(await screen.findByRole('button', { name: /Dates$/ }))
  await user.click(
    within(await screen.findByRole('listbox')).getByRole('option', { name: example }),
  )

  await waitFor(() => expect(saved).toEqual([{ display: { date_style: 'short' } }]))
  expect(
    await screen.findByText((text) => text.startsWith(`Now reads: ${example} ·`)),
  ).toBeInTheDocument()

  // Relative dates are on until turned off.
  await user.click(screen.getByRole('checkbox', { name: 'Say Today, Yesterday and Tomorrow' }))
  await waitFor(() => expect(saved.at(-1)).toEqual({ display: { relative_dates: false } }))
})
