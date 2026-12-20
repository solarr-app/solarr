import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { noPageViews, type PageViews } from '../api/queries'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { Pager } from '../ui'
import { useResponsivePaging } from './responsive-paging'

/**
 * A paged list's rows per page are chosen beside its page control and
 * remembered for that list on the reader's account (ADR-0068).
 */

afterEach(() => vi.unstubAllGlobals())

function stubPreferences() {
  const saved: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      saved.push(await request.json())
      return Response.json({ detail: 'not answered in this test' }, { status: 500 })
    }),
  )
  return { saved }
}

/** A list of `total` rows, paged as Blocklist pages it, reporting what it would ask. */
function PagedList({ total }: Readonly<{ total: number }>) {
  const [page, setPage] = useState(3)
  const paging = useResponsivePaging(page, setPage, 'blocklist')
  return (
    <>
      <p data-testid="asked">{`page ${paging.page}, ${paging.pageSize} rows`}</p>
      <Pager
        onPage={setPage}
        page={paging.page}
        pages={Math.ceil(total / paging.pageSize)}
        size={paging.size}
        total={total}
      />
    </>
  )
}

function remembering(blocklist: PageViews['blocklist']) {
  return {
    ...sessionFor('viewer'),
    preferences: { libraryLayout: null, pages: { ...noPageViews, blocklist } },
  }
}

test('a remembered page size is what the list asks for', async () => {
  stubPreferences()

  renderApp(<PagedList total={500} />, { session: remembering({ pageSize: 100 }) })

  expect(await screen.findByTestId('asked')).toHaveTextContent('page 3, 100 rows')
  expect(screen.getByRole('button', { name: /100 per page/ })).toBeInTheDocument()
})

test('choosing a size remembers it for this list and returns to the first page', async () => {
  const { saved } = stubPreferences()
  const user = userEvent.setup()
  const { container } = renderApp(<PagedList total={500} />, {
    session: remembering({ pageSize: null }),
  })
  expect(await screen.findByTestId('asked')).toHaveTextContent('page 3, 50 rows')

  await user.click(screen.getByRole('button', { name: /50 per page/ }))
  const listbox = await screen.findByRole('listbox')
  expect(
    within(listbox)
      .getAllByRole('option')
      .map((option) => option.textContent),
  ).toEqual(['10 per page', '25 per page', '50 per page', '100 per page', '200 per page'])
  await user.click(within(listbox).getByRole('option', { name: '25 per page' }))

  // Drawn at once, before the host answers.
  expect(screen.getByTestId('asked')).toHaveTextContent('page 1, 25 rows')
  await waitFor(() => expect(saved).toEqual([{ pages: { blocklist: { page_size: 25 } } }]))
  await expectNoAccessibilityViolations(container)
})

test('a size stays reachable on a single page, but not when the smallest holds every row', async () => {
  stubPreferences()

  const { unmount } = renderApp(<PagedList total={40} />, {
    session: remembering({ pageSize: 100 }),
  })
  // One page of 100: no page control, but the size can still be made smaller.
  expect(await screen.findByRole('button', { name: /100 per page/ })).toBeInTheDocument()
  expect(screen.queryByRole('navigation', { name: 'Pagination' })).toBeNull()
  unmount()

  renderApp(<PagedList total={8} />, { session: remembering({ pageSize: 100 }) })
  await screen.findByTestId('asked')
  expect(screen.queryByRole('button', { name: /per page/ })).toBeNull()
})

test('a session with no account to remember into offers no size', async () => {
  stubPreferences()

  renderApp(<PagedList total={500} />, {
    session: { ...sessionFor('admin'), preferences: null, principal: 'api_key', user: null },
  })

  expect(await screen.findByTestId('asked')).toHaveTextContent('page 3, 50 rows')
  expect(screen.getByRole('navigation', { name: 'Pagination' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /per page/ })).toBeNull()
})
