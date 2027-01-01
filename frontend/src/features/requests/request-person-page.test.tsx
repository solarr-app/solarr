import { Link } from '@tanstack/react-router'
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { renderApp, sessionFor } from '../../test/render'
import { RequestPersonPage } from './request-person-page'

afterEach(() => {
  vi.unstubAllGlobals()
})

test('RequestPersonPage merges duplicate credits in All view and supports filtering', async () => {
  const user = userEvent.setup()
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      Response.json({
        biography: 'A '.repeat(180).trim(),
        birthday: '1967-10-03',
        credits: [
          {
            department: 'cast',
            popularity: 90,
            role: 'Self',
            title: {
              abridged: null,
              authors: [],
              has_backdrop: false,
              has_poster: false,
              holding: { files: 1, items: 1, so_far: false, status: 'available' },
              kind: 'movie',
              namespace: 'tmdb',
              narrators: [],
              original_title: 'Dune',
              overview: '',
              rating: 8.2,
              request_status: null,
              title: 'Dune',
              value: '438631',
              year: 2021,
            },
          },
          {
            department: 'crew',
            popularity: 95,
            role: 'Director',
            title: {
              abridged: null,
              authors: [],
              has_backdrop: false,
              has_poster: false,
              holding: { files: 1, items: 1, so_far: false, status: 'available' },
              kind: 'movie',
              namespace: 'tmdb',
              narrators: [],
              original_title: 'Dune',
              overview: '',
              rating: 8.2,
              request_status: null,
              title: 'Dune',
              value: '438631',
              year: 2021,
            },
          },
          {
            department: 'crew',
            popularity: 60,
            role: 'Creator',
            title: {
              abridged: null,
              authors: [],
              has_backdrop: false,
              has_poster: false,
              holding: null,
              kind: 'series',
              namespace: 'tmdb',
              narrators: [],
              original_title: 'Show One',
              overview: '',
              rating: 7.5,
              request_status: null,
              title: 'Show One',
              value: '99',
              year: 2025,
            },
          },
        ],
        deathday: null,
        external_links: [{ kind: 'imdb', url: 'https://www.imdb.com/name/nm0898288/' }],
        has_image: false,
        known_for: 'Directing',
        name: 'Denis Villeneuve',
        namespace: 'tmdb',
        place_of_birth: 'Bécancour, Québec, Canada',
        value: '137426',
      }),
    ),
  )

  renderApp(<RequestPersonPage namespace="tmdb" value="137426" />)

  expect(
    await screen.findByRole('heading', { level: 1, name: 'Denis Villeneuve' }),
  ).toBeInTheDocument()
  const grid = screen.getByTestId('person-credits-grid')
  expect(within(grid).getAllByRole('listitem')).toHaveLength(2)
  expect(within(grid).getByText('Self · Director')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'IMDb' })).toHaveAttribute(
    'href',
    'https://www.imdb.com/name/nm0898288/',
  )

  await user.click(screen.getByRole('button', { name: 'Show full biography' }))
  expect(screen.getByRole('button', { name: 'Show less' })).toBeInTheDocument()

  await user.click(screen.getByRole('checkbox', { name: 'Hide available' }))
  expect(within(screen.getByTestId('person-credits-grid')).getAllByRole('listitem')).toHaveLength(1)
  expect(
    within(screen.getByTestId('person-credits-grid')).getByText('Show One'),
  ).toBeInTheDocument()
})

test.each([
  ['editor', 'Back to My requests'],
  ['requester', 'Back to My requests'],
  ['admin', 'Back to Requests'],
] as const)(
  'RequestPersonPage labels the /requests origin Back link for %s as %s',
  async (role, expectedLabel) => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        Response.json({
          biography: '',
          birthday: null,
          credits: [],
          deathday: null,
          external_links: [],
          has_image: false,
          known_for: 'Directing',
          name: 'Denis Villeneuve',
          namespace: 'tmdb',
          place_of_birth: '',
          value: '137426',
        }),
      ),
    )
    const user = userEvent.setup()
    renderApp(
      <Link
        params={{ namespace: 'tmdb', value: '137426' }}
        state={{ origin: { search: { status: 'active' }, to: '/requests' } }}
        to="/discover/people/$namespace/$value"
      >
        Open person
      </Link>,
      {
        initialPath: '/requests?status=active',
        pages: {
          '/discover/people/$namespace/$value': () => (
            <RequestPersonPage namespace="tmdb" value="137426" />
          ),
        },
        session: sessionFor(role),
      },
    )
    await user.click(await screen.findByRole('link', { name: 'Open person' }))
    expect(await screen.findByRole('link', { name: expectedLabel })).toHaveAttribute(
      'href',
      '/requests?status=active',
    )
  },
)
