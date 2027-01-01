import { QueryClient } from '@tanstack/react-query'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { sceneNumbersQuery } from '../api/scene-numbers'
import { narrowDataQuery } from '../design/use-media-query'
import { expectNoAccessibilityViolations } from '../test/axe'
import { mediaKinds, mediaKindsWithoutAudiobookSearch } from '../test/media-kinds'
import { setMedia } from '../test/media'
import { renderApp, sessionFor } from '../test/render'
import { TargetPage } from './target-page'

/**
 * Coverage of the stored metadata on a target's detail page.
 *
 * The rule these tests exist to hold is the host's own (ADR-0026, and the
 * docstring on `TargetMetadataResponse`): the document is null when nobody ever
 * asked a provider, and a blank *inside* an answered document is the provider's
 * own blank. Those are two different facts and the page has to render them
 * differently — the first as nothing at all, the second as nothing at all *and
 * never as the word "Unknown"*, which would be this page inventing an answer.
 */

type Handler = (request: Request) => Response | Promise<Response>
/** A canned body, or a handler for a route whose answer changes as it is used. */
type Bodies = Readonly<Record<string, unknown>>

function stubHost(bodies: Bodies): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const path = new URL(request.url).pathname
      const body = bodies[path]
      if (path === '/api/v1/file-organization' && body === undefined)
        return Promise.resolve(Response.json({ operations: [] }))
      if (path === '/api/v1/search-operations' && body === undefined)
        return Promise.resolve(Response.json([]))
      // A title's page also reads its own history; empty unless asked.
      if (path === '/api/v1/history' && body === undefined)
        return Promise.resolve(
          Response.json({ items: [], page: 1, page_size: 10, pages: 1, total: 0 }),
        )
      if (body === undefined)
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      if (typeof body === 'function') return Promise.resolve((body as Handler)(request))
      return Promise.resolve(Response.json(body))
    }),
  )
  return { requests }
}

function sent(requests: readonly Request[], method: string, path: string): Request[] {
  return requests.filter(
    (request) => request.method === method && new URL(request.url).pathname === path,
  )
}

function profile(key: string, name: string) {
  return {
    cutoff: null,
    cutoff_format_score: 0,
    domain: 'video',
    format_scores: {},
    groups: [['webdl-1080p']],
    id: 1,
    key,
    language: null,
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name,
    upgrade_allowed: true,
  }
}

const profiles = [profile('any', 'Any'), profile('web', 'Web')]

const item = {
  acquisition: null,
  dated: '1994-01-26',
  file: {
    path: '/tv/b5/s01e01.mkv',
    quality: 'webdl-1080p',
    release_title: 'B5.S01E01',
    size: 1_500_000_000,
    incomplete: false,
    parts: [
      {
        path: '/tv/b5/s01e01.mkv',
        role: 'primary',
        size: 1_500_000_000,
        position: 0,
        missing: false,
      },
    ],
  },
  group: null,
  key: 's01e01',
  label: 'S01E01',
  monitored: true,
  ordering: [1, 1],
  unreleased: false,
  wanted_reason: null,
}

const metadata = {
  alternate_titles: [{ source: 'tvdb', title: 'B5' }],
  certification: 'TV-PG',
  genres: ['Science Fiction', 'Drama'],
  identifiers: [
    { namespace: 'imdb', value: 'tt0105946' },
    { namespace: 'tvdb', value: '70726' },
  ],
  network: 'PTEN',
  original_language: 'en',
  original_title: 'Babylon 5',
  overview: 'A space station in neutral territory becomes the last best hope for peace.',
  provider: 'tvdb-main',
  ratings: [{ source: 'tvdb', value: 8.4, votes: 1234 }],
  refreshed: '2026-08-25T09:41:00Z',
  runtime_minutes: 44,
  status: 'Ended',
  studio: '',
}

function target(overrides: Readonly<Record<string, unknown>> = {}) {
  return {
    aired: null,
    assigned_profile: null,
    release: null,
    details: { added: '2024-05-01T10:00:00Z', monitored: true, path: '/tv/babylon-5' },
    effective_profile: 'any',
    future_items: null,
    file_count: 1,
    item_count: 1,
    items: [item],
    key: 'babylon-5',
    kind: 'series',
    metadata: null,
    missing_count: 0,
    monitored: true,
    owner: 'tv',
    poster: true,
    target: 'tv/babylon-5',
    title: 'Babylon 5',
    year: 1994,
    ...overrides,
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('technical metadata stays reachable in a keyboard-operable disclosure', async () => {
  stubHost({ '/api/v1/library/tv/babylon-5': target({ metadata }) })
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  expect(
    await screen.findByText(
      'A space station in neutral territory becomes the last best hope for peace.',
    ),
  ).toBeInTheDocument()

  // What tells the title apart is read without opening anything.
  for (const fact of [
    'Series',
    'PTEN',
    'Ended',
    '44 min',
    'TV-PG',
    'Science Fiction, Drama',
    'TheTVDB 8.4',
  ]) {
    expect(screen.getByText(fact)).toBeInTheDocument()
  }
  expect(screen.getByRole('link', { name: 'IMDb' })).toHaveAttribute(
    'href',
    'https://www.imdb.com/title/tt0105946/',
  )
  expect(screen.getByText('any (inherited)')).toBeInTheDocument()

  // Housekeeping is not part of the initial reading path, and alternate
  // titles are intentionally omitted from the page altogether.
  expect(screen.queryByText('/tv/babylon-5')).not.toBeInTheDocument()
  expect(screen.queryByText('8.4 from 1,234 votes')).not.toBeInTheDocument()
  expect(screen.queryByText('B5 (tvdb)')).not.toBeInTheDocument()

  const details = screen.getByRole('button', { name: 'Details' })
  details.focus()
  await userEvent.keyboard('{Enter}')

  expect(screen.getByText('/tv/babylon-5')).toBeInTheDocument()
  expect(screen.getByText('8.4 from 1,234 votes')).toBeInTheDocument()
  expect(screen.getByText('Original language')).toBeInTheDocument()
  expect(screen.getByText('en')).toBeInTheDocument()
  // A snapshot says how old it is and who gave it, or the ratings above are
  // numbers whose age only the host knows.
  expect(screen.getByText(/Fetched from tvdb-main on/)).toBeInTheDocument()
  expect(screen.getByText(/Fetched from tvdb-main on/).textContent).toContain('2026')
  const imdb = screen.getByRole('link', { name: 'imdb tt0105946' })
  expect(imdb.getAttribute('href')).toBe('https://www.imdb.com/title/tt0105946/')
  expect(imdb.getAttribute('rel')).toContain('noreferrer')
  expect(screen.getByText('tvdb 70726')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'tvdb 70726' })).not.toBeInTheDocument()
  // Opening technical details must not bring the alternate-title list back.
  expect(screen.queryByText('B5 (tvdb)')).not.toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

test('target tags are replaced in one deliberate write and survive the refreshed detail', async () => {
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': target({ tag_ids: [1] }),
    '/api/v1/library/tv/babylon-5/tags': () =>
      Response.json({ key: 'babylon-5', owner: 'tv', tag_ids: [1, 2] }),
    '/api/v1/tags': [
      { id: 1, label: 'Keep' },
      { id: 2, label: 'Anime' },
    ],
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await user.click(await screen.findByRole('button', { name: 'Tags: Keep' }))
  expect(await screen.findByRole('checkbox', { name: 'Keep' })).toBeChecked()
  await user.click(screen.getByRole('checkbox', { name: 'Anime' }))
  await user.click(screen.getByRole('button', { name: 'Save tags' }))

  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/library/tv/babylon-5/tags')).toHaveLength(1),
  )
  expect(await sent(requests, 'PUT', '/api/v1/library/tv/babylon-5/tags')[0]?.json()).toEqual({
    tag_ids: [1, 2],
  })
})

test('an unsaved tag choice does not follow navigation to another target with the same saved tags', async () => {
  stubHost({
    '/api/v1/library/movie/arrival': target({
      key: 'arrival',
      kind: 'movie',
      owner: 'movie',
      tag_ids: [1],
      target: 'movie/arrival',
      title: 'Arrival',
    }),
    '/api/v1/library/tv/babylon-5': target({ tag_ids: [1] }),
    '/api/v1/tags': [
      { id: 1, label: 'Keep' },
      { id: 2, label: 'Anime' },
    ],
  })
  const user = userEvent.setup()
  function Journey() {
    const [arrival, setArrival] = useState(false)
    return (
      <>
        <button onClick={() => setArrival(true)} type="button">
          Next target
        </button>
        <TargetPage itemKey={arrival ? 'arrival' : 'babylon-5'} owner={arrival ? 'movie' : 'tv'} />
      </>
    )
  }
  renderApp(<Journey />)

  await user.click(await screen.findByRole('button', { name: 'Tags: Keep' }))
  await user.click(await screen.findByRole('checkbox', { name: 'Anime' }))
  expect(screen.getByRole('checkbox', { name: 'Anime' })).toBeChecked()
  await user.keyboard('{Escape}')
  await user.click(screen.getByRole('button', { name: 'Next target' }))

  expect(
    await screen.findByRole('heading', { level: 1, name: 'Arrival (1994)' }),
  ).toBeInTheDocument()
  await user.click(await screen.findByRole('button', { name: 'Tags: Keep' }))
  expect(await screen.findByRole('checkbox', { name: 'Anime' })).not.toBeChecked()
})

test('a host without tags offers the way to create one', async () => {
  stubHost({ '/api/v1/library/tv/babylon-5': target({ tag_ids: [] }), '/api/v1/tags': [] })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('button', { name: 'Add tags' }))
  expect(await screen.findByRole('link', { name: 'Create a tag' })).toHaveAttribute(
    'href',
    '/settings/tags',
  )
})

test('a provider blank is rendered as the nothing it is, never as a placeholder', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target({
      metadata: {
        ...metadata,
        genres: [],
        identifiers: [],
        network: '',
        overview: '',
        // What an unreleased title comes with: unknown, not a fact of zero.
        ratings: [{ source: 'tmdb', value: 0, votes: 0 }],
        runtime_minutes: 0,
      },
    }),
  })
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByText('Ended')
  await userEvent.click(screen.getByRole('button', { name: 'Details' }))

  // The document answered, so the provenance line is available; the fields
  // the provider left blank are simply absent.
  expect(screen.getByText(/Fetched from tvdb-main on/)).toBeInTheDocument()
  expect(screen.getByText('Ended')).toBeInTheDocument()
  expect(screen.queryByText(/ min$/)).not.toBeInTheDocument()
  expect(screen.queryByText(/TMDB/)).not.toBeInTheDocument()
  expect(screen.queryByText(/votes/)).not.toBeInTheDocument()
  expect(screen.queryByText('External IDs')).not.toBeInTheDocument()
  // The blank overview is the provider's own answer. Printing "Unknown" over it
  // would be this page claiming something the provider never said.
  expect(screen.queryByText(/Unknown/)).not.toBeInTheDocument()
  // 'Studio' is blank in the shared fixture too, and never had a chip.
  expect(screen.queryByText('Studio')).not.toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

test('a target nobody fetched metadata for renders no metadata at all', async () => {
  stubHost({ '/api/v1/library/tv/babylon-5': target() })
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  // The host's own facts still render: they do not come from a provider.
  await userEvent.click(await screen.findByRole('button', { name: 'Details' }))
  expect(screen.getByText('/tv/babylon-5')).toBeInTheDocument()
  expect(screen.getByText('any (inherited)')).toBeInTheDocument()

  // Nothing that would only exist if a provider had answered — including the
  // provenance line, which would otherwise name a provider that never spoke.
  expect(screen.queryByText(/Fetched from/)).not.toBeInTheDocument()
  expect(screen.queryByText(/ min$/)).not.toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'IMDb' })).not.toBeInTheDocument()
  expect(screen.queryByText('External IDs')).not.toBeInTheDocument()
  expect(screen.queryByText(/Unknown/)).not.toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

/** The same episode's file under a second name, as another episode's own file. */
function fileAt(path: string, size: number | null) {
  return { ...item.file, path, size, parts: [{ ...item.file.parts[0]!, path, size }] }
}

test.each([
  {
    second: item.file.size,
    shown: ['2 of 2 with files', '2.8GB'],
    title: 'every file reports one',
  },
  // The host records a file whose size it was never told. Adding up the rest
  // would understate it, so no total is stated.
  { second: null, shown: ['2 of 2 with files'], title: 'one file does not report its own' },
])('the size of the title when $title', async ({ second, shown }) => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target({
      file_count: 2,
      item_count: 2,
      items: [
        item,
        { ...item, file: fileAt('/tv/b5/s01e02.mkv', second), key: 's01e02', label: 'S01E02' },
      ],
    }),
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const counts = await screen.findByText('2 of 2 with files')
  expect([...(counts.parentElement?.children ?? [])].map((fact) => fact.textContent)).toEqual(shown)
})

test('a file two episodes share counts once in the size of the title', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target({
      file_count: 2,
      item_count: 2,
      items: [item, { ...item, key: 's01e02', label: 'S01E02' }],
    }),
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const counts = await screen.findByText('2 of 2 with files')
  expect([...(counts.parentElement?.children ?? [])].map((fact) => fact.textContent)).toEqual([
    '2 of 2 with files',
    '1.4GB',
  ])
})

test.each([
  { aired: '1998-11-25', release: '2031-01-09', shown: 'Next: S01E02 on Jan 9, 2031' },
  // Two that day: the first of them is next, the last is latest.
  { aired: '1994-01-26', release: null, shown: 'Latest: S01E01b on Jan 26, 1994' },
])('a title says when it airs next, or last did: $shown', async ({ aired, release, shown }) => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target({
      aired,
      item_count: 4,
      items: [
        { ...item, dated: '1994-01-26' },
        { ...item, dated: '1994-01-26', key: 's01e01b', label: 'S01E01b' },
        { ...item, dated: '2031-01-09', file: null, key: 's01e02', label: 'S01E02' },
        { ...item, dated: '2031-01-09', file: null, key: 's01e03', label: 'S01E03' },
      ],
      release,
    }),
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  expect(await screen.findByText(shown)).toBeInTheDocument()
})

test('a title that is one item shows its file, with no table, counts or choosing', async () => {
  const consoleError = vi.spyOn(console, 'error')
  const { requests } = stubHost({
    '/api/v1/library/movie/arrival': movie(null),
    '/api/v1/library/movie/arrival/monitoring': () => Response.json(movie(null)),
  })
  const { container } = renderApp(<TargetPage itemKey="arrival" owner="movie" />)

  const file = await screen.findByRole('region', { name: 'File' })
  expect(within(file).getByText('/tv/b5/s01e01.mkv')).toBeInTheDocument()
  expect(within(file).getByRole('button', { name: 'Remove file: Arrival' })).toBeInTheDocument()
  expect(screen.queryByRole('region', { name: 'Items' })).not.toBeInTheDocument()
  expect(within(file).queryByRole('table')).not.toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  expect(screen.queryByText(/of 1|1 item/)).not.toBeInTheDocument()

  // Watched or not: one toggle that states the whole title, never a preset.
  const monitored = screen.getByRole('button', { name: 'Monitored' })
  expect(monitored).toHaveAttribute('aria-pressed', 'true')
  await userEvent.click(monitored)
  const path = '/api/v1/library/movie/arrival/monitoring'
  await waitFor(() => expect(sent(requests, 'PUT', path)).toHaveLength(1))
  expect(await sent(requests, 'PUT', path)[0]?.json()).toEqual({ preset: 'none' })
  await expectNoAccessibilityViolations(container)
  // The file and the history beside it are told apart by key.
  expect(
    consoleError.mock.calls.filter((call) => call.map(String).join(' ').includes('same key')),
  ).toEqual([])
  consoleError.mockRestore()
})

test('each file states what ffprobe found in it, under its own row', async () => {
  const video = {
    bit_depth: 10,
    bitrate: 0,
    codec: 'hevc',
    codec_tag: '',
    fps: 23.976,
    hdr: 'hdr10',
    height: 1080,
    profile: 'Main 10',
    scan_type: 'Progressive',
    width: 1920,
  }
  const track = (language: string) => ({
    bitrate: 0,
    channel_layout: '5.1(side)',
    channels: 6,
    codec: 'eac3',
    codec_tag: '',
    language,
    profile: '',
    title: '',
  })
  stubHost({
    '/api/v1/library/tv/babylon-5': target({
      file_count: 2,
      item_count: 2,
      items: [item, { ...item, key: 's01e02', label: 'S01E02' }],
    }),
    '/api/v1/library/tv/babylon-5/media': [
      {
        analysed: '2026-10-25T10:00:00Z',
        error: null,
        item: 's01e01',
        state: 'analysed',
        media: {
          audio: [track('ger'), track('eng'), track('jpn'), track('deu')],
          container: 'matroska,webm',
          duration_seconds: 2640,
          subtitles: [
            { codec: 'subrip', forced: true, hearing_impaired: false, language: 'spa', title: '' },
          ],
          video,
        },
        path: '/tv/b5/s01e01.mkv',
      },
      {
        analysed: '2026-10-25T10:00:00Z',
        error: 'moov atom not found',
        state: 'failed',
        item: 's01e02',
        media: null,
        path: '/tv/b5/s01e02.mkv',
      },
    ],
  })
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const details = await screen.findByRole('button', { name: 'Details for S01E01' })
  expect(details).toHaveAttribute('aria-expanded', 'false')
  expect(screen.queryByText('/tv/b5/s01e01.mkv')).not.toBeInTheDocument()
  await userEvent.click(details)
  await userEvent.click(screen.getByRole('button', { name: 'Details for S01E02' }))
  expect(details).toHaveAttribute('aria-expanded', 'true')
  // What the host knows of the file, and the rare act of letting it go.
  expect(screen.getAllByText('/tv/b5/s01e01.mkv')).not.toHaveLength(0)
  expect(screen.getAllByText('B5.S01E01')).not.toHaveLength(0)
  expect(screen.getByRole('button', { name: 'Remove file: S01E01' })).toBeInTheDocument()

  expect(await screen.findByText('1920×1080 · HEVC · HDR10 · EAC3 5.1')).toBeInTheDocument()
  // Each language once, in the file's order, however its tracks abbreviate it.
  expect(screen.getByText('Audio: German, English, Japanese')).toBeInTheDocument()
  expect(screen.getByText('Subtitles: Spanish')).toBeInTheDocument()
  expect(screen.getByText('ffprobe could not read this file')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

/**
 * The profile control (US-001).
 *
 * The two facts the control has to keep apart are "what this target was told to
 * use" and "what it will actually select releases with". They differ exactly
 * when nothing was told, which is why "inherit the default" is an option that
 * sends null rather than the absence of a choice.
 */

/** A host whose target read reflects the assignment the last PUT made. */
function stubAssignableHost(): { requests: Request[] } {
  let assigned: string | null = null
  return stubHost({
    '/api/v1/library/tv/babylon-5': () =>
      Response.json(
        target({
          assigned_profile: assigned,
          effective_profile: assigned ?? 'any',
          metadata: null,
        }),
      ),
    '/api/v1/quality-profile-assignments': async (request: Request) => {
      const body = (await request.json()) as { profile: string | null }
      assigned = body.profile
      return Response.json({
        assigned,
        effective: profile(assigned ?? 'any', assigned === 'web' ? 'Web' : 'Any'),
        target: 'tv/babylon-5',
      })
    },
    '/api/v1/quality-profiles': profiles,
  })
}

/** Alternative titles and scene numbering are looked up now and then, under Details. */
async function openDetails(): Promise<void> {
  await userEvent.click(await screen.findByRole('button', { name: 'Details' }))
}

async function chooseProfile(option: string): Promise<void> {
  await userEvent.click(await screen.findByRole('button', { name: /Quality profile/ }))
  await userEvent.click(await screen.findByRole('option', { name: option }))
}

test('inheriting the default is a choice that sends null, not an omitted field', async () => {
  const { requests } = stubAssignableHost()
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByText('Any (inherited)')
  await chooseProfile('Web')
  expect(await screen.findByText('Web (assigned to this title)')).toBeInTheDocument()
  expect(screen.queryByText(/\(inherited\)/)).not.toBeInTheDocument()
  expect(await sent(requests, 'PUT', '/api/v1/quality-profile-assignments')[0]?.json()).toEqual({
    profile: 'web',
    target: 'tv/babylon-5',
  })

  await chooseProfile('Inherit the default profile')

  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/quality-profile-assignments')).toHaveLength(2),
  )
  // Null, and the field is present: the host requires it precisely so that a
  // body saying nothing is refused rather than answered with a silent no-op.
  const body = (await sent(requests, 'PUT', '/api/v1/quality-profile-assignments')[1]?.json()) as {
    profile: string | null
  }
  expect(body).toEqual({ profile: null, target: 'tv/babylon-5' })
  expect('profile' in body).toBe(true)

  // And the default it landed on is named, rather than left for the reader to
  // go and look up.
  expect(await screen.findByText('Any (inherited)')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('by keyboard, the profile select keeps focus while its write is out and refuses another', async () => {
  // Pending, not disabled; a disabled trigger dropped focus to the page.
  let answer: () => void = () => undefined
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': () => Response.json(target()),
    '/api/v1/quality-profile-assignments': () =>
      new Promise<Response>((resolve) => {
        answer = () =>
          resolve(
            Response.json({
              assigned: 'web',
              effective: profile('web', 'Web'),
              target: 'tv/babylon-5',
            }),
          )
      }),
    '/api/v1/quality-profiles': profiles,
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  await screen.findByText('Any (inherited)')

  const trigger = screen.getByRole('button', { name: /Quality profile/ })
  trigger.focus()
  await user.keyboard('{Enter}')
  const listbox = await screen.findByRole('listbox')
  await waitFor(() => expect(within(listbox).getAllByRole('option')[0]).toHaveFocus())
  await user.keyboard('{ArrowDown}{ArrowDown}{Enter}')
  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/quality-profile-assignments')).toHaveLength(1),
  )

  await waitFor(() => expect(trigger).toHaveFocus())
  expect(trigger).toBeEnabled()
  expect(trigger).toHaveAttribute('aria-disabled', 'true')
  await user.keyboard('{Enter}')
  expect(screen.queryByRole('listbox')).toBeNull()

  answer()
  await waitFor(() => expect(trigger).not.toHaveAttribute('aria-disabled'))
  expect(trigger).toHaveFocus()
  expect(sent(requests, 'PUT', '/api/v1/quality-profile-assignments')).toHaveLength(1)
})

test("a real profile keyed default stays distinct from inheriting the deployment's default", async () => {
  let assigned: string | null = 'default'
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': () =>
      Response.json(
        target({
          assigned_profile: assigned,
          effective_profile: assigned ?? 'any',
        }),
      ),
    '/api/v1/quality-profile-assignments': async (request: Request) => {
      const body = (await request.json()) as { profile: string | null }
      assigned = body.profile
      return Response.json({
        assigned,
        effective: profile(assigned ?? 'any', assigned === null ? 'Any' : 'Built-in default'),
        target: 'tv/babylon-5',
      })
    },
    '/api/v1/quality-profiles': [...profiles, profile('default', 'Built-in default')],
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const profileControl = await screen.findByRole('button', { name: /Quality profile/ })
  await waitFor(() => expect(profileControl).toHaveTextContent('Built-in default'))

  await chooseProfile('Inherit the default profile')
  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/quality-profile-assignments')).toHaveLength(1),
  )
  expect(await sent(requests, 'PUT', '/api/v1/quality-profile-assignments')[0]?.json()).toEqual({
    profile: null,
    target: 'tv/babylon-5',
  })

  await chooseProfile('Built-in default')
  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/quality-profile-assignments')).toHaveLength(2),
  )
  expect(await sent(requests, 'PUT', '/api/v1/quality-profile-assignments')[1]?.json()).toEqual({
    profile: 'default',
    target: 'tv/babylon-5',
  })
})

test('a refused profile change is announced in the host own words', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    '/api/v1/quality-profile-assignments': () =>
      Response.json({ detail: 'no quality profile is stored under web' }, { status: 422 }),
    '/api/v1/quality-profiles': profiles,
  })
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByText('Any (inherited)')
  await chooseProfile('Web')

  expect(await screen.findByText('The profile did not change')).toBeInTheDocument()
  expect(screen.getByText('no quality profile is stored under web')).toBeInTheDocument()
  // The refusal did not rewrite the page: the target still reads as inherited.
  expect(screen.getByText('Any (inherited)')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('an assignment to a profile this page never read is shown, not blanked', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target({
      assigned_profile: 'archival',
      effective_profile: 'archival',
    }),
    '/api/v1/quality-profiles': profiles,
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  // The profile list does not carry it, so the host's own key is the name. A
  // blank here would hide a real assignment.
  expect(await screen.findByText('archival (assigned to this title)')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /Quality profile/ })).toHaveTextContent('archival')
  expect(screen.queryByText('Select an item')).not.toBeInTheDocument()
})

test('the detail page reads its name, then identity, then the settings that change it', async () => {
  stubHost({ '/api/v1/library/tv/babylon-5': target({ ...twoEpisodes, metadata }) })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const overview = await screen.findByText(
    'A space station in neutral territory becomes the last best hope for peace.',
  )
  // The way back is the top bar's; the page opens with the title.
  const heading = screen.getByRole('heading', { level: 1, name: 'Babylon 5 (1994)' })
  expect(screen.queryByRole('link', { name: 'Back to the library' })).toBeNull()
  const poster = screen.getByAltText('Babylon 5')
  const monitoring = screen.getByText('Monitoring')
  const profile = screen.getByRole('button', { name: /Quality profile/ })
  const follows = (first: Node, second: Node) =>
    (first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0

  expect(follows(heading, poster)).toBe(true)
  expect(follows(poster, overview)).toBe(true)
  // Configuration follows identity instead of opening the page.
  expect(follows(overview, monitoring)).toBe(true)
  expect(follows(monitoring, profile)).toBe(true)
})

test('a title that cannot be read still opens with one page heading', async () => {
  stubHost({})
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  // The harness draws no heading for a page that draws its own, so this h1 is
  // the page's: the route's name until there is a title to name.
  await screen.findByRole('button', { name: /Try again/ })
  expect(screen.getAllByRole('heading', { level: 1 }).map((node) => node.textContent)).toEqual([
    'Library entry',
  ])
})

test('organizing files is in the title menu before removal, not a panel of its own', async () => {
  stubHost({ '/api/v1/library/tv/babylon-5': target() })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const media = await screen.findByRole('region', { name: 'Babylon 5 (1994)' })
  await userEvent.click(within(media).getByRole('button', { name: 'More actions for Babylon 5' }))
  expect(screen.getAllByRole('menuitem').map((entry) => entry.textContent)).toEqual([
    'Organize files',
    'Refresh',
    'Remove',
  ])
  expect(screen.queryByRole('region', { name: 'Organize files' })).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('menuitem', { name: 'Organize files' }))
  const dialog = await screen.findByRole('dialog', { name: 'Organize files' })
  expect(
    await within(dialog).findByRole('button', { name: 'Preview the new names' }),
  ).toBeInTheDocument()
  await expectNoAccessibilityViolations(dialog)
})

test('seasons start folded, and a press on an episode opens its description and file', async () => {
  const season = { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 }
  const words = 'Sinclair remembers the Line.'
  stubHost({
    '/api/v1/library/tv/babylon-5': target({
      item_count: 2,
      items: [
        { ...item, file: fileAt('/tv/b5/s01e01.mkv', 1024), group: season },
        { ...item, file: null, group: season, key: 's01e02', label: 'S01E02' },
      ],
    }),
    '/api/v1/library/tv/babylon-5/descriptions': [
      { has_image: true, item: 's01e01', overview: words },
    ],
  })
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const toggle = await screen.findByRole('button', { name: /^Season 1/ })
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  expect(screen.queryByText('S01E01')).not.toBeInTheDocument()
  await userEvent.click(toggle)

  const overview = await screen.findByText(words)
  const details = screen.getByRole('button', { name: 'Details for S01E01' })
  const row = overview.closest('[data-row-key]') as HTMLElement
  expect(new URL((row.querySelector('img') as HTMLImageElement).src).pathname).toBe(
    '/api/v1/library/tv/babylon-5/items/s01e01/image',
  )
  await userEvent.click(overview)
  expect(details).toHaveAttribute('aria-expanded', 'true')
  expect(screen.getByText('/tv/b5/s01e01.mkv')).toBeInTheDocument()
  // A control in the row does its own work and leaves the row as it is.
  await userEvent.click(within(row).getByRole('checkbox', { name: 'Choose S01E01' }))
  expect(details).toHaveAttribute('aria-expanded', 'true')
  await userEvent.click(overview)
  expect(details).toHaveAttribute('aria-expanded', 'false')
  // With neither a file nor a description there is nothing to open.
  expect(screen.queryByRole('button', { name: 'Details for S01E02' })).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('on a phone a tap in the dialog of a row leaves the row and the dialog open', async () => {
  setMedia({ [narrowDataQuery]: true })
  const season = { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 }
  stubHost({
    '/api/v1/library/tv/babylon-5': target({
      item_count: 2,
      items: [
        { ...item, file: fileAt('/tv/b5/s01e01.mkv', 1024), group: season },
        { ...item, file: null, group: season, key: 's01e02', label: 'S01E02' },
      ],
    }),
    '/api/v1/library/tv/babylon-5/descriptions': [
      { has_image: false, item: 's01e01', overview: 'Sinclair remembers the Line.' },
      { has_image: false, item: 's01e02', overview: 'Short, and all there.' },
    ],
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  await userEvent.click(await screen.findByRole('button', { name: /^Season 1/ }))
  await userEvent.click(await screen.findByText('Sinclair remembers the Line.'))
  await userEvent.click(screen.getByRole('button', { name: 'Remove file: S01E01' }))
  const dialog = await screen.findByRole('dialog')
  await userEvent.click(within(dialog).getByRole('heading'))
  expect(dialog).toBeInTheDocument()
  expect(within(dialog).getByRole('heading')).toBeInTheDocument()
  // Nothing more to say of it than it already does.
  expect(screen.getByText('Short, and all there.')).toBeInTheDocument()
  expect(
    screen.queryByRole('button', { hidden: true, name: 'Details for S01E02' }),
  ).not.toBeInTheDocument()
})

test('a viewer reads the target without a single control that would change it', async () => {
  const season = { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 }
  stubHost({
    '/api/v1/library/tv/babylon-5': target({
      item_count: 2,
      items: [
        { ...item, group: season, wanted_reason: 'below the cutoff' },
        { ...item, group: season, key: 's01e02', label: 'S01E02' },
      ],
    }),
    '/api/v1/quality-profiles': profiles,
    '/api/v1/tags': [],
  })
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, {
    session: sessionFor('viewer'),
  })

  const media = await screen.findByRole('region', { name: 'Babylon 5 (1994)' })
  await userEvent.click(screen.getByRole('button', { name: /^Season 1/ }))
  expect(screen.getByText('S01E01')).toBeInTheDocument()
  // What is set is still said; only the means to change it is gone.
  expect(screen.getByText('Monitoring')).toBeInTheDocument()
  expect(await screen.findByText('Any (inherited)')).toBeInTheDocument()
  for (const name of [/^More actions/, /^Search/, /tags/i]) {
    expect(within(media).queryByRole('button', { name })).not.toBeInTheDocument()
  }
  expect(screen.queryByRole('button', { name: /Monitor S01E01/ })).not.toBeInTheDocument()
  expect(screen.getByText('Season 1')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /items in Season 1/ })).not.toBeInTheDocument()
  expect(screen.getAllByText('Monitored').length).toBeGreaterThan(0)
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Quality profile/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Save tags/ })).not.toBeInTheDocument()
  // No tags is said as none, not as an invitation to go and create one.
  expect(await screen.findByText('None')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Create a tag' })).toBeNull()
  await expectNoAccessibilityViolations(container)
})

test('an editor manages the target that a viewer can only read', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': twoEpisodes,
    '/api/v1/quality-profiles': profiles,
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { session: sessionFor('editor') })

  const media = await screen.findByRole('region', { name: 'Babylon 5 (1994)' })
  expect(
    within(media).getByRole('button', { name: 'More actions for Babylon 5' }),
  ).toBeInTheDocument()
  expect(within(media).getByRole('button', { name: 'Search monitored' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /Monitor S01E01/ })).toBeInTheDocument()
  expect(await screen.findByRole('button', { name: /Quality profile/ })).toBeInTheDocument()
})

test("a host refusal for the reader's role is said as that, not as the host's words", async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    '/api/v1/quality-profile-assignments': () =>
      Response.json({ detail: 'this requires library.manage' }, { status: 403 }),
    '/api/v1/quality-profiles': profiles,
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByText('Any (inherited)')
  await chooseProfile('Web')

  expect(await screen.findByText('The profile did not change')).toBeInTheDocument()
  expect(
    screen.getByText("Your role can't do this. Ask an administrator if you need it."),
  ).toBeInTheDocument()
  expect(screen.queryByText('this requires library.manage')).not.toBeInTheDocument()
})

function movie(availability: Readonly<Record<string, unknown>> | null) {
  return target({
    availability,
    items: [{ ...item, dated: null, key: 'default', label: 'Arrival', ordering: [0] }],
    key: 'arrival',
    kind: 'movie',
    owner: 'movie',
    target: 'movie/arrival',
    title: 'Arrival',
    year: 2016,
  })
}

const stages = ['announced', 'in_cinemas', 'released']

test("a movie's minimum availability is chosen here and today's verdict follows it", async () => {
  let minimum = 'released'
  const { requests } = stubHost({
    '/api/v1/library/movie/arrival': () =>
      Response.json(movie({ available: minimum !== 'released', dated: true, minimum, stages })),
    '/api/v1/library/movie/arrival/availability': async (request: Request) => {
      minimum = ((await request.json()) as { minimum: string }).minimum
      return Response.json(
        movie({ available: minimum !== 'released', dated: true, minimum, stages }),
      )
    },
    '/api/v1/quality-profiles': profiles,
  })
  const { container } = renderApp(<TargetPage itemKey="arrival" owner="movie" />)

  const control = await screen.findByRole('button', { name: /Minimum availability/ })
  expect(control).toHaveTextContent('Released')
  expect(
    screen.getByText('Not yet available: only a search you start can grab it.'),
  ).toBeInTheDocument()

  await userEvent.click(control)
  await userEvent.click(await screen.findByRole('option', { name: 'In cinemas' }))

  expect(
    await screen.findByText('Available: RSS sync and the automatic search may grab it.'),
  ).toBeInTheDocument()
  const writes = sent(requests, 'PUT', '/api/v1/library/movie/arrival/availability')
  expect(writes).toHaveLength(1)
  expect(await writes[0]?.json()).toEqual({ minimum: 'in_cinemas' })
  await expectNoAccessibilityViolations(container)
})

test('a title whose media type holds nothing back offers no availability control', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target({ availability: null }),
    '/api/v1/quality-profiles': profiles,
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('button', { name: /Quality profile/ })
  expect(screen.queryByRole('button', { name: /Minimum availability/ })).not.toBeInTheDocument()
  expect(screen.queryByText(/only a search you start/)).not.toBeInTheDocument()
})

test('a viewer reads the minimum availability without a control to change it', async () => {
  stubHost({
    '/api/v1/library/movie/arrival': movie({
      available: true,
      dated: false,
      minimum: 'announced',
      stages,
    }),
    '/api/v1/quality-profiles': profiles,
  })
  renderApp(<TargetPage itemKey="arrival" owner="movie" />, { session: sessionFor('viewer') })

  expect(await screen.findByText('Minimum availability: Announced')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Minimum availability/ })).not.toBeInTheDocument()
})

const numberings = ['standard', 'daily', 'anime']

test('a series says what its metadata suggests, and is numbered only when told to', async () => {
  let current = 'standard'
  const series = () =>
    target({
      numbering: {
        choices: numberings,
        current,
        suggested: current === 'anime' ? null : 'anime',
      },
    })
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': () => Response.json(series()),
    '/api/v1/library/tv/babylon-5/numbering': async (request: Request) => {
      current = ((await request.json()) as { numbering: string }).numbering
      return Response.json(series())
    },
    '/api/v1/quality-profiles': profiles,
  })
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const control = await screen.findByRole('button', { name: /Numbering/ })
  expect(control).toHaveTextContent('Standard')
  expect(screen.getByText(/Metadata suggests Anime/)).toBeInTheDocument()
  const writes = () => sent(requests, 'PUT', '/api/v1/library/tv/babylon-5/numbering')
  expect(writes()).toHaveLength(0)
  await expectNoAccessibilityViolations(container)

  await userEvent.click(control)
  await userEvent.click(await screen.findByRole('option', { name: 'Anime' }))

  await waitFor(() => expect(screen.queryByText(/Metadata suggests/)).not.toBeInTheDocument())
  expect(control).toHaveTextContent('Anime')
  expect(writes()).toHaveLength(1)
  expect(await writes()[0]?.json()).toEqual({ numbering: 'anime' })
})

test('a viewer reads the numbering without a control or a suggestion to act on', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target({
      numbering: { choices: numberings, current: 'daily', suggested: 'anime' },
    }),
    '/api/v1/quality-profiles': profiles,
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { session: sessionFor('viewer') })

  expect(await screen.findByText('Numbering: Daily')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Numbering/ })).not.toBeInTheDocument()
  expect(screen.queryByText(/Metadata suggests/)).not.toBeInTheDocument()
})

test('a movie no provider dates says so rather than reading as merely early', async () => {
  stubHost({
    '/api/v1/library/movie/arrival': movie({
      available: false,
      dated: false,
      minimum: 'released',
      stages,
    }),
    '/api/v1/quality-profiles': profiles,
  })
  renderApp(<TargetPage itemKey="arrival" owner="movie" />)

  expect(
    await screen.findByText(
      'No release date known yet: only a search you start can grab it. Refresh the title or lower its minimum availability.',
    ),
  ).toBeInTheDocument()
  expect(screen.queryByText(/Not yet available/)).not.toBeInTheDocument()
})

test("the title's own history asks the host for that title and names each event's episode", async () => {
  // "what happened to this title" is answered by the host's History
  // read narrowed to the title, so its total and pages are the title's own
  // rather than a filter over one global page.
  const event = (position: number, state: string, items: readonly string[]) => ({
    acquisition: `acq-${position}`,
    item_summary: position === 2 ? 'S01E02 · The Parliament of Dreams' : 'S01E01',
    items,
    key: 'babylon-5',
    message: state === 'failed' ? 'no video file in the download' : '',
    owner: 'tv',
    position,
    quality: 'webdl-1080p',
    recorded: '2026-08-22T13:13:10Z',
    release_title: `Babylon.5.S01E0${position}.1080p.WEB-DL-GRP`,
    state,
    target: 'tv/babylon-5',
    title: 'Babylon 5',
  })
  const second = {
    ...item,
    key: 's01e02',
    label: 'S01E02',
    name: 'The Parliament of Dreams',
    ordering: [1, 2],
  }
  const { requests } = stubHost({
    '/api/v1/history': {
      items: [event(2, 'failed', ['s01e02']), event(1, 'imported', ['s01e01'])],
      page: 1,
      page_size: 10,
      pages: 3,
      total: 21,
    },
    '/api/v1/library/tv/babylon-5': target({ item_count: 2, items: [item, second] }),
  })
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const section = await screen.findByTestId('target-history')
  const toggle = within(section).getByRole('button', { name: /^History/ })
  const reads = () =>
    sent(requests, 'GET', '/api/v1/history').map((request) => new URL(request.url).searchParams)
  // History is heavy and stays folded until the user opens it: no host read
  // fires on initial page load.
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  expect(reads()).toHaveLength(0)
  expect(within(section).queryByTestId('history-rows')).not.toBeInTheDocument()

  const user = userEvent.setup()
  await user.click(toggle)
  const log = await within(section).findByTestId('history-rows')
  expect(reads()).toHaveLength(1)
  expect(reads()[0]?.get('target')).toBe('tv/babylon-5')
  expect(reads()[0]?.get('page')).toBe('1')

  // Newest first, each naming its episode and release; the title is the
  // page's own, so the rows do not repeat it as a link.
  const rows = within(log).getAllByRole('listitem')
  expect(rows.map((row) => row.textContent)).toEqual([
    expect.stringMatching(/Failed.*S01E02 · The Parliament of Dreams.*Babylon\.5\.S01E02/),
    expect.stringMatching(/Imported.*S01E01.*Babylon\.5\.S01E01/),
  ])
  // The item list names it the same way, and an unnamed episode by number alone.
  expect(screen.getAllByText('S01E02 · The Parliament of Dreams')).toHaveLength(2)
  expect(screen.getAllByText('S01E01')).toHaveLength(2)
  expect(within(log).queryByRole('link', { name: 'Babylon 5' })).not.toBeInTheDocument()
  expect(within(rows[0] ?? section).getAllByText('no video file in the download')[0]).toBeVisible()
  expect(within(section).getByText('21 events')).toBeInTheDocument()

  // Paged by the host, never by slicing what it sent.
  await user.click(within(section).getByRole('button', { name: 'Next page' }))
  await waitFor(() => expect(reads()).toHaveLength(2))
  expect(reads()[1]?.get('page')).toBe('2')
  expect(reads()[1]?.get('target')).toBe('tv/babylon-5')
  await expectNoAccessibilityViolations(container)
})

test('a pending file reading refetches until its analysis lands', async () => {
  let reads = 0
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': target({ items: [item] }),
    '/api/v1/settings/media-analysis': { enabled: true, ffprobe: '/usr/bin/ffprobe' },
    '/api/v1/library/tv/babylon-5/media': () => {
      reads += 1
      return Response.json([
        {
          item: item.key,
          path: item.file.path,
          analysed: reads === 1 ? null : '2026-10-25T10:00:00Z',
          state: reads === 1 ? 'pending' : 'analysed',
          media:
            reads === 1
              ? null
              : {
                  container: 'mkv',
                  duration_seconds: 60,
                  video: null,
                  audio: [
                    {
                      codec: 'aac',
                      channels: 2,
                      language: 'jpn',
                      channel_layout: 'stereo',
                      bitrate: 0,
                      codec_tag: '',
                      profile: '',
                      title: '',
                    },
                  ],
                  subtitles: [],
                },
          error: null,
        },
      ])
    },
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  expect(await screen.findByText('Audio: Japanese', {}, { timeout: 4000 })).toBeInTheDocument()
  expect(sent(requests, 'GET', '/api/v1/library/tv/babylon-5/media')).toHaveLength(2)
})

test('a returning visit asks again about a file still pending', async () => {
  const pending = {
    analysed: null,
    error: null,
    item: item.key,
    media: null,
    path: item.file.path,
    state: 'pending',
  }
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': target({ items: [item] }),
    '/api/v1/settings/media-analysis': { enabled: true, ffprobe: '/usr/bin/ffprobe' },
    '/api/v1/library/tv/babylon-5/media': [pending],
  })
  // An earlier visit spent its whole wait on this cached query.
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  for (let update = 0; update < 40; update += 1) {
    queryClient.setQueryData(
      ['target', 'tv', 'babylon-5', 'media'],
      new Map([[item.key, { ...pending, state: 'pending' as const }]]),
    )
  }
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { queryClient })
  // The visit's own read, then the restarted wait asks again; counted over
  // the query's whole cache life, that wait would already be spent.
  await waitFor(
    () => expect(sent(requests, 'GET', '/api/v1/library/tv/babylon-5/media')).toHaveLength(2),
    { timeout: 7000 },
  )
}, 10_000)

const aliasesPath = '/api/v1/series/babylon-5/aliases'

function textboxes(name: string): HTMLInputElement[] {
  return screen.getAllByRole('textbox', { name }) as HTMLInputElement[]
}

type StubAlias = {
  season: number | null
  scene_season?: number | null
  title: string
  shared_with?: object[]
}

/** Aliases as the host answers them: none shared or removed unless a stub says so. */
function heldAliases(...aliases: StubAlias[]) {
  return {
    aliases: aliases.map((alias) => ({ scene_season: null, shared_with: [], ...alias })),
    key: 'babylon-5',
    removed: [] as StubAlias[],
  }
}

test('a removed title is listed and restored without retyping it', async () => {
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    [aliasesPath]: async (request: Request) =>
      request.method === 'PUT'
        ? Response.json(
            heldAliases(...((await request.json()) as { aliases: StubAlias[] }).aliases),
          )
        : Response.json({
            ...heldAliases({ season: null, title: 'B5' }),
            removed: [
              { scene_season: 1, season: 2, title: 'Babylon Five' },
              { scene_season: null, season: 4, title: 'Babylon Five' },
            ],
          }),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Alternative titles.*1 title/ }))
  const removed = screen.getByRole('region', { name: 'Removed titles' })
  expect(within(removed).getByText('Babylon Five')).toBeInTheDocument()
  expect(within(removed).getByText('Season 2')).toBeInTheDocument()
  expect(within(removed).getByText('Season 4')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await user.click(screen.getByRole('button', { name: 'Restore Babylon Five' }))
  // The title is back with every season it stood for, focused, and
  // no longer offered for restoring.
  expect(textboxes('Title').map((field) => field.value)).toEqual([
    'B5',
    'Babylon Five',
    'Babylon Five',
  ])
  expect(textboxes('Title')[1]).toHaveFocus()
  expect(screen.queryByRole('region', { name: 'Removed titles' })).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Save titles' }))

  await waitFor(() => expect(sent(requests, 'PUT', aliasesPath)).toHaveLength(1))
  expect(await sent(requests, 'PUT', aliasesPath)[0]?.json()).toEqual({
    aliases: [
      { scene_season: null, season: null, title: 'B5' },
      { scene_season: 1, season: 2, title: 'Babylon Five' },
      { scene_season: null, season: 4, title: 'Babylon Five' },
    ],
  })
})

test('a series alternative title is tied to a season and saved as the whole list', async () => {
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    [aliasesPath]: async (request: Request) =>
      request.method === 'PUT'
        ? Response.json(
            heldAliases(...((await request.json()) as { aliases: StubAlias[] }).aliases),
          )
        : Response.json(
            heldAliases({ season: null, title: 'B5' }, { season: null, title: 'Babylon Five' }),
          ),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Alternative titles.*2 titles/ }))
  expect(textboxes('Title').map((field) => field.value)).toEqual(['B5', 'Babylon Five'])
  const save = screen.getByRole('button', { name: 'Save titles' })
  expect(save).toBeDisabled()

  await user.click(screen.getByRole('button', { name: 'Remove alternative title 2' }))
  // Focus stays in the list, on the row now at the removed one's place.
  expect(textboxes('Title')[0]).toHaveFocus()
  await user.click(screen.getByRole('button', { name: 'Add a title' }))
  await user.type(textboxes('Title')[1] as HTMLElement, 'Babylon 5 The Gathering')
  await user.type(textboxes('Season')[1] as HTMLElement, 'one')
  // A season that is not a number is said at the field and cannot be sent.
  expect(
    screen.getByText('Enter a season number, or leave it empty for all seasons'),
  ).toBeInTheDocument()
  expect(save).toBeDisabled()
  await user.clear(textboxes('Season')[1] as HTMLElement)
  await user.type(textboxes('Season')[1] as HTMLElement, '0')
  await user.click(save)

  await waitFor(() => expect(sent(requests, 'PUT', aliasesPath)).toHaveLength(1))
  expect(await sent(requests, 'PUT', aliasesPath)[0]?.json()).toEqual({
    aliases: [
      { scene_season: null, season: null, title: 'B5' },
      { scene_season: null, season: 0, title: 'Babylon 5 The Gathering' },
    ],
  })
  // The host's answer is what the editor now holds: nothing is left to save,
  // and the Save button keeps focus, held rather than disabled.
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'Save titles' })).toHaveAttribute(
      'aria-disabled',
      'true',
    ),
  )
  expect(screen.getByRole('button', { name: 'Save titles' })).toHaveFocus()
  expect(textboxes('Season').map((field) => field.value)).toEqual(['', '0'])
  await expectNoAccessibilityViolations(container)
})

test('a title whose releases number its season as another states both', async () => {
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    [aliasesPath]: async (request: Request) =>
      request.method === 'PUT'
        ? Response.json(
            heldAliases(...((await request.json()) as { aliases: StubAlias[] }).aliases),
          )
        : Response.json(heldAliases({ season: 2, title: 'B5 Arc' })),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Alternative titles.*1 title/ }))
  const save = screen.getByRole('button', { name: 'Save titles' })
  await user.type(textboxes('Release season')[0] as HTMLElement, '1')
  expect(save).toBeEnabled()
  // Alone it stands for nothing: the season beside it is needed too.
  await user.clear(textboxes('Season')[0] as HTMLElement)
  expect(
    screen.getByText('Enter a season number with a season beside it, or leave it empty'),
  ).toBeInTheDocument()
  expect(save).toBeDisabled()
  await user.type(textboxes('Season')[0] as HTMLElement, '2')
  await user.click(save)

  await waitFor(() => expect(sent(requests, 'PUT', aliasesPath)).toHaveLength(1))
  expect(await sent(requests, 'PUT', aliasesPath)[0]?.json()).toEqual({
    aliases: [{ scene_season: 1, season: 2, title: 'B5 Arc' }],
  })
  await expectNoAccessibilityViolations(container)
})

test('a title is listed again to give it another season', async () => {
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    [aliasesPath]: async (request: Request) =>
      request.method === 'PUT'
        ? Response.json(
            heldAliases(...((await request.json()) as { aliases: StubAlias[] }).aliases),
          )
        : Response.json(heldAliases({ scene_season: 1, season: 2, title: 'B5 Arc' })),
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Alternative titles.*1 title/ }))
  await user.click(screen.getByRole('button', { name: 'Add a title' }))
  await user.type(textboxes('Title')[1] as HTMLElement, 'B5 Arc')
  await user.type(textboxes('Season')[1] as HTMLElement, '5')
  await user.type(textboxes('Release season')[1] as HTMLElement, '2')
  await user.click(screen.getByRole('button', { name: 'Save titles' }))

  await waitFor(() => expect(sent(requests, 'PUT', aliasesPath)).toHaveLength(1))
  expect(await sent(requests, 'PUT', aliasesPath)[0]?.json()).toEqual({
    aliases: [
      { scene_season: 1, season: 2, title: 'B5 Arc' },
      { scene_season: 2, season: 5, title: 'B5 Arc' },
    ],
  })
  expect(await screen.findByRole('button', { name: /Alternative titles.*2 titles/ })).toBeVisible()
  expect(textboxes('Release season').map((field) => field.value)).toEqual(['1', '2'])
})

test('a refused alternative title list keeps the edit and says why', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    [aliasesPath]: (request: Request) =>
      request.method === 'PUT'
        ? Response.json({ detail: "ambiguous title binding: 'b5!'" }, { status: 422 })
        : Response.json(heldAliases({ season: 2, title: 'B5' })),
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Alternative titles/ }))
  expect(textboxes('Season')[0]?.value).toBe('2')
  await user.click(screen.getByRole('button', { name: 'Add a title' }))
  await user.type(textboxes('Title')[1] as HTMLElement, 'b5!')
  await user.click(screen.getByRole('button', { name: 'Save titles' }))

  expect(await screen.findByText(/ambiguous title binding/)).toBeInTheDocument()
  expect(textboxes('Title')[1]?.value).toBe('b5!')
})

test('a season title another series also binds says its packs match neither', async () => {
  const shared = { key: 'crusade', title: 'Crusade', year: null }
  stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    [aliasesPath]: heldAliases(
      { season: 2, shared_with: [shared], title: 'B5 Second Arc' },
      { season: null, title: 'B5' },
    ),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Alternative titles.*2 titles/ }))
  const notice = /Also a title of Crusade, so a season pack named only by this title/
  expect(screen.getAllByText(notice)).toHaveLength(1)
  await expectNoAccessibilityViolations(container)

  // The host's verdict was about the saved title: an edit no longer states it.
  await user.type(textboxes('Title')[0] as HTMLElement, ' Part 2')
  expect(screen.queryByText(notice)).not.toBeInTheDocument()
  await user.clear(textboxes('Title')[0] as HTMLElement)
  await user.type(textboxes('Title')[0] as HTMLElement, 'B5 Second Arc')
  expect(screen.getByText(notice)).toBeInTheDocument()
})

test('same-titled series sharing a season title are told apart by year', async () => {
  const office = (key: string, year: number | null) => ({ key, title: 'The Office', year })
  stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    [aliasesPath]: heldAliases({
      season: 2,
      shared_with: [
        office('office-uk', 2001),
        office('office-us', 2005),
        { key: 'b', title: 'Bones', year: 2005 },
      ],
      title: 'B5 Arc',
    }),
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Alternative titles.*1 title/ }))
  // A title no other holder repeats keeps its plain name.
  expect(
    screen.getByText(/Also a title of The Office \(2001\), The Office \(2005\), Bones, so/),
  ).toBeInTheDocument()
})

test('a refetch that only changes which series share a title keeps unsaved rows', async () => {
  let reads = 0
  stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    [aliasesPath]: () => {
      reads += 1
      const sharedWith = reads === 1 ? [] : [{ key: 'crusade', title: 'Crusade', year: 1999 }]
      return Response.json(heldAliases({ season: 2, shared_with: sharedWith, title: 'B5 Arc' }))
    },
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { queryClient })

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Alternative titles.*1 title/ }))
  await user.click(screen.getByRole('button', { name: 'Add a title' }))
  await user.type(textboxes('Title')[1] as HTMLElement, 'Unsaved Title')
  await queryClient.invalidateQueries({ queryKey: ['series-aliases', 'babylon-5'] })

  expect(await screen.findByText(/Also a title of Crusade/)).toBeInTheDocument()
  expect(textboxes('Title').map((field) => field.value)).toEqual(['B5 Arc', 'Unsaved Title'])
})

test('a viewer reads the alternative titles and their seasons without controls', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': target(),
    [aliasesPath]: heldAliases({ scene_season: 1, season: 2, title: 'B5 Second Arc' }),
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { session: sessionFor('viewer') })

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Alternative titles.*1 title/ }))
  expect(screen.getByText('B5 Second Arc')).toBeInTheDocument()
  expect(screen.getByText('Season 2')).toBeInTheDocument()
  expect(screen.getByText('Releases say season 1')).toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: 'Title' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Save titles' })).not.toBeInTheDocument()
})

test('a movie has no series alternative titles to edit', async () => {
  const { requests } = stubHost({
    '/api/v1/library/movie/blade-runner': target({
      key: 'blade-runner',
      kind: 'movie',
      owner: 'movie',
      target: 'movie/blade-runner',
      title: 'Blade Runner',
    }),
  })
  renderApp(<TargetPage itemKey="blade-runner" owner="movie" />)

  expect(await screen.findByRole('heading', { name: /Blade Runner/ })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Alternative titles/ })).not.toBeInTheDocument()
  expect(requests.some((request) => request.url.includes('/aliases'))).toBe(false)
})

const scenePath = '/api/v1/series/babylon-5/scene-numbers'
const twoEpisodes = target({
  item_count: 2,
  items: [item, { ...item, key: 's01e02', label: 'S01E02', ordering: [1, 2] }],
})

test('a series with no scene numbering entered does not show the section', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': twoEpisodes,
    [scenePath]: { key: 'babylon-5', scene_numbers: [] },
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { queryClient })

  await openDetails()
  expect(await screen.findByRole('button', { name: /Alternative titles/ })).toBeInTheDocument()
  await waitFor(() =>
    expect(queryClient.getQueryData(sceneNumbersQuery('babylon-5').queryKey)).toEqual([]),
  )
  expect(screen.queryByRole('button', { name: /Scene numbering/ })).not.toBeInTheDocument()
})

test('scene numbering that could not be read is reported, not hidden as none', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': twoEpisodes,
    [scenePath]: () => Response.json({ detail: 'unavailable' }, { status: 500 }),
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  expect(await screen.findByRole('button', { name: /Scene numbering/ })).toBeInTheDocument()
})

test("an episode's scene numbering is edited and saved as the whole list", async () => {
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': twoEpisodes,
    [scenePath]: async (request: Request) =>
      request.method === 'PUT'
        ? Response.json({ key: 'babylon-5', ...(await request.json()) })
        : Response.json({
            key: 'babylon-5',
            scene_numbers: [{ absolute: 14, episode: 's01e02', number: null, season: null }],
          }),
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Scene numbering.*1 episode/ }))
  await user.click(screen.getByRole('button', { name: 'Add an episode' }))
  await user.type(textboxes('Scene season')[1] as HTMLElement, '2')
  // A season without its episode number cannot be saved.
  expect(screen.getByRole('button', { name: 'Save scene numbering' })).toBeDisabled()
  expect(screen.getByText('Enter the scene season and episode together')).toBeInTheDocument()
  await user.type(textboxes('Scene episode')[1] as HTMLElement, '1')
  await user.click(screen.getByRole('button', { name: 'Save scene numbering' }))

  await waitFor(() => expect(sent(requests, 'PUT', scenePath)).toHaveLength(1))
  const [put] = sent(requests, 'PUT', scenePath)
  expect(await put?.json()).toEqual({
    scene_numbers: [
      { absolute: 14, episode: 's01e02', number: null, season: null, source: 'manual' },
      { absolute: null, episode: 's01e01', number: 1, season: 2, source: 'manual' },
    ],
  })
  expect(
    await screen.findByRole('button', { name: /Scene numbering.*2 episodes/ }),
  ).toBeInTheDocument()
})

test('removing the last scene numbering keeps the editor for the visit', async () => {
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': twoEpisodes,
    [scenePath]: async (request: Request) =>
      request.method === 'PUT'
        ? Response.json({ key: 'babylon-5', ...(await request.json()) })
        : Response.json({
            key: 'babylon-5',
            scene_numbers: [{ absolute: 14, episode: 's01e02', number: null, season: null }],
          }),
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Scene numbering.*1 episode/ }))
  await user.click(screen.getByRole('button', { name: 'Remove the scene numbering of S01E02' }))
  await user.click(screen.getByRole('button', { name: 'Save scene numbering' }))

  expect(
    await screen.findByRole('button', { name: /Scene numbering.*0 episodes/ }),
  ).toBeInTheDocument()
  expect(await sent(requests, 'PUT', scenePath)[0]?.json()).toEqual({ scene_numbers: [] })
  expect(screen.getByText('Releases number every episode as TVDB does')).toBeInTheDocument()
})

test('a new scene numbering row starts on an episode no row numbers yet', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': twoEpisodes,
    [scenePath]: {
      key: 'babylon-5',
      scene_numbers: [{ absolute: 14, episode: 's01e02', number: null, season: null }],
    },
  })
  const user = userEvent.setup()
  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Scene numbering.*1 episode/ }))
  expect(textboxes('Scene absolute').map((field) => field.value)).toEqual(['14'])
  await expectNoAccessibilityViolations(container)
  // The new row starts on an episode no row numbers yet.
  await user.click(screen.getByRole('button', { name: 'Add an episode' }))
  await user.type(textboxes('Scene absolute')[1] as HTMLElement, '15')
  expect(screen.getByRole('button', { name: 'Save scene numbering' })).toBeEnabled()
  expect(screen.queryByText('Another row already numbers this episode')).not.toBeInTheDocument()
  // Every episode now has a row, so there is none left to add.
  expect(screen.getByRole('button', { name: 'Add an episode' })).toBeDisabled()
})

test('two rows numbering one episode cannot be saved', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': twoEpisodes,
    [scenePath]: {
      key: 'babylon-5',
      scene_numbers: [{ absolute: 14, episode: 's01e02', number: null, season: null }],
    },
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Scene numbering.*1 episode/ }))
  await user.click(screen.getByRole('button', { name: 'Add an episode' }))
  await user.type(textboxes('Scene absolute')[1] as HTMLElement, '15')
  const pickers = screen.getAllByRole('button', { name: /Episode/ })
  await user.click(pickers[1] as HTMLElement)
  await user.click(await screen.findByRole('option', { name: 'S01E02' }))

  // Each of the two rows says so.
  expect(await screen.findAllByText('Another row already numbers this episode')).toHaveLength(2)
  expect(screen.getByRole('button', { name: 'Save scene numbering' })).toBeDisabled()
})

test('a viewer reads the scene numbering without controls', async () => {
  stubHost({
    '/api/v1/library/tv/babylon-5': twoEpisodes,
    [scenePath]: {
      key: 'babylon-5',
      scene_numbers: [{ absolute: 14, episode: 's01e02', number: 1, season: 2 }],
    },
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { session: sessionFor('viewer') })

  await openDetails()
  await user.click(await screen.findByRole('button', { name: /Scene numbering.*1 episode/ }))
  const row = screen.getByText(/season 2 episode 1.*absolute 14/).closest('li')
  expect(row?.textContent).toMatch(/^S01E02/)
  expect(row?.textContent).toContain('Manual')
  expect(screen.queryByRole('button', { name: 'Save scene numbering' })).not.toBeInTheDocument()
})

test('TheXEM scene numbers show provenance and editing one row keeps others from TheXEM', async () => {
  const { requests } = stubHost({
    '/api/v1/library/tv/babylon-5': twoEpisodes,
    [scenePath]: async (request: Request) =>
      request.method === 'PUT'
        ? Response.json({
            key: 'babylon-5',
            scene_numbers: (
              (await request.json()) as {
                scene_numbers: Array<{
                  episode: string
                  season: number | null
                  number: number | null
                  absolute: number | null
                  source: 'manual' | 'thexem'
                }>
              }
            ).scene_numbers.map((entry) => ({
              ...entry,
              unverified: false,
            })),
          })
        : Response.json({
            key: 'babylon-5',
            scene_numbers: [
              {
                absolute: 10,
                episode: 's01e01',
                number: 1,
                season: 2,
                source: 'thexem',
                unverified: false,
              },
              {
                absolute: 11,
                episode: 's01e02',
                number: 2,
                season: 2,
                source: 'thexem',
                unverified: true,
              },
            ],
          }),
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await openDetails()
  await user.click(
    await screen.findByRole('button', { name: /Scene numbering.*2 episodes.*From TheXEM/ }),
  )
  expect(screen.getByTestId('scene-numbers-source')).toHaveTextContent('From TheXEM')
  expect(screen.getByText('TheXEM')).toBeInTheDocument()
  expect(screen.getByText('TheXEM (estimated)')).toBeInTheDocument()

  // Editing a TheXEM row and typing the original value back restores TheXEM and keeps Save disabled.
  const secondEpisode = textboxes('Scene episode')[1] as HTMLElement
  await user.clear(secondEpisode)
  await user.type(secondEpisode, '2')
  expect(screen.getByText('TheXEM (estimated)')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Save scene numbering' })).toBeDisabled()

  // Edit the second row only: it becomes Manual while the first stays TheXEM.
  await user.clear(secondEpisode)
  await user.type(secondEpisode, '9')
  await user.click(screen.getByRole('button', { name: 'Save scene numbering' }))

  await waitFor(() => expect(sent(requests, 'PUT', scenePath)).toHaveLength(1))
  expect(await sent(requests, 'PUT', scenePath)[0]?.json()).toEqual({
    scene_numbers: [
      { absolute: 10, episode: 's01e01', number: 1, season: 2, source: 'thexem' },
      { absolute: 11, episode: 's01e02', number: 9, season: 2, source: 'manual' },
    ],
  })
  expect(await screen.findByTestId('scene-numbers-source')).toHaveTextContent(
    'From TheXEM, with manual overrides',
  )
})

test('saving tags keeps the popover open and retains focus off document.body', async () => {
  let saved = [1]
  stubHost({
    '/api/v1/library/tv/babylon-5': () => Response.json(target({ tag_ids: saved })),
    '/api/v1/library/tv/babylon-5/tags': async (request: Request) => {
      const body = (await request.clone().json()) as { tag_ids: number[] }
      saved = body.tag_ids
      return Response.json({ tag_ids: saved })
    },
    '/api/v1/tags': [
      { id: 1, label: 'Keep' },
      { id: 2, label: 'Anime' },
    ],
  })
  const user = userEvent.setup()
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await user.click(await screen.findByRole('button', { name: 'Tags: Keep' }))
  await user.click(await screen.findByRole('checkbox', { name: 'Anime' }))
  const save = screen.getByRole('button', { name: 'Save tags' })
  await user.click(save)

  await waitFor(() => expect(save).toHaveAttribute('aria-disabled', 'true'))
  expect(screen.getByRole('dialog', { name: 'Tags' })).toBeInTheDocument()
  expect(document.activeElement).not.toBe(document.body)
})

/** A book of forty chapters, the last one gone from disk. */
function book(overrides: Readonly<Record<string, unknown>> = {}) {
  const parts = Array.from({ length: 40 }, (_unused, index) => ({
    missing: index === 39,
    path: `/books/dune/${index + 1}.mp3`,
    position: index + 1,
    role: 'primary',
    size: 1_073_741_824,
  }))
  const chapter = {
    ...item,
    dated: null,
    file: {
      incomplete: true,
      parts,
      path: '/books/dune/1.mp3',
      quality: 'mp3-high',
      release_title: '',
      size: 40 * 1_073_741_824,
    },
    key: 'default',
    label: 'Dune',
    ordering: [1],
  }
  return target({
    effective_profile: 'spoken',
    future_items: null,
    items: [chapter],
    key: 'dune',
    kind: 'audiobook',
    owner: 'audiobook',
    target: 'audiobook/dune',
    title: 'Dune',
    ...overrides,
  })
}

test('a book with a chapter gone reads as incomplete, and says which file', async () => {
  stubHost({
    '/api/v1/library/audiobook/dune': book(),
    '/api/v1/media-kinds': mediaKindsWithoutAudiobookSearch,
    '/api/v1/quality-profiles': [
      profile('any', 'Any'),
      { ...profile('spoken', 'Spoken'), domain: 'audiobook' },
    ],
  })
  renderApp(<TargetPage itemKey="dune" owner="audiobook" />)

  const panel = await screen.findByRole('region', { name: 'File' })
  expect(within(panel).getByText('Incomplete')).toBeInTheDocument()
  expect(within(panel).getByText('1 file missing')).toBeInTheDocument()
  // What is on disk, not what the record once held.
  expect(within(panel).getByText(/39GB/)).toBeInTheDocument()
  expect(within(panel).queryByText(/40GB/)).not.toBeInTheDocument()
  expect(panel).toHaveAttribute('data-tone', 'attention')
  const missing = within(panel).getByText('Missing').closest('dt')?.nextElementSibling
  expect(missing).toHaveTextContent('/books/dune/40.mp3')
  expect(missing).not.toHaveTextContent('/books/dune/39.mp3')
  // This host searches for no audiobook.
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: 'Search' })).not.toBeInTheDocument(),
  )
  expect(screen.queryByRole('button', { name: 'Search by hand' })).not.toBeInTheDocument()
  await userEvent.click(await screen.findByRole('button', { name: /Quality profile/ }))
  expect(await screen.findByRole('option', { name: 'Spoken' })).toBeInTheDocument()
  expect(screen.queryByRole('option', { name: 'Any' })).not.toBeInTheDocument()
})

test('items the host never searches for keep monitoring and files, with no search', async () => {
  const chapters = book().items[0]!
  stubHost({
    '/api/v1/library/audiobook/dune': book({
      item_count: 2,
      items: [chapters, { ...chapters, file: null, key: 'second', label: 'Second edition' }],
      missing_count: 1,
    }),
    '/api/v1/media-kinds': mediaKindsWithoutAudiobookSearch,
  })
  renderApp(<TargetPage itemKey="dune" owner="audiobook" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose Dune' }))
  expect(await screen.findByRole('button', { name: 'Unmonitor' })).toBeInTheDocument()
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: /^Search/ })).not.toBeInTheDocument(),
  )
})

// -- an audiobook ----------------------------------------------------------

function audiobookTarget(overrides: Readonly<Record<string, unknown>> = {}) {
  return target({
    availability: { available: true, dated: true, minimum: 'released', stages: ['released'] },
    file_count: 0,
    items: [{ ...item, file: null, key: 'default', label: 'Dune', ordering: [0] }],
    key: 'dune',
    kind: 'audiobook',
    missing_count: 1,
    owner: 'audiobook',
    target: 'audiobook/dune',
    title: 'Dune',
    ...overrides,
  })
}

function release(id: string, overrides: Readonly<Record<string, unknown>> = {}) {
  return {
    accepted: true,
    category: null,
    format_score: 0,
    grabbable: true,
    id,
    indexer: 'indexer-1',
    indexer_name: 'Indexer',
    info_url: null,
    languages: [],
    matched_formats: [],
    protocol: 'torrent',
    published: null,
    quality: 'm4b-high',
    reason: 'accepted as M4B',
    seeders: 5,
    size: 500_000_000,
    title: 'Frank Herbert - Dune M4B',
    ...overrides,
  }
}

async function searchBookByHand(
  releases: Handler,
  extra: Bodies = {},
  options: Parameters<typeof renderApp>[1] = {},
) {
  const host = stubHost({
    '/api/v1/library/audiobook/dune': audiobookTarget(),
    '/api/v1/media-kinds': mediaKinds,
    '/api/v1/releases': releases,
    ...extra,
  })
  renderApp(<TargetPage itemKey="dune" owner="audiobook" />, options)
  await userEvent.click(await screen.findByRole('button', { name: 'Search by hand' }))
  return host
}

test("a book's page offers the search and lists its releases", async () => {
  const { requests } = await searchBookByHand(() => Response.json([release('r1')]))

  expect(await screen.findByTestId('release-candidates')).toHaveTextContent(
    'Frank Herbert - Dune M4B',
  )
  const asked = new URL(sent(requests, 'GET', '/api/v1/releases')[0]?.url ?? 'http://x/')
  expect(asked.searchParams.get('target')).toBe('audiobook/dune')
  expect(asked.searchParams.getAll('items')).toEqual(['default'])
  // Behind the dialog, so hidden from the accessibility tree while it is open.
  expect(screen.getByRole('button', { hidden: true, name: 'Search' })).toBeInTheDocument()
})

function refusal(code: string): Handler {
  return () =>
    Response.json(
      { detail: { code, message: 'no indexer searches this kind of title' } },
      { status: 404 },
    )
}

test('a book no indexer searches for says so and links to the indexers', async () => {
  await searchBookByHand(refusal('no_indexer_for_kind'))

  expect(await screen.findByText('no indexer searches this kind of title')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Open indexer settings' })).toHaveAttribute(
    'href',
    '/settings/indexers',
  )
})

test('another refusal of the search, in the same words, links nowhere', async () => {
  await searchBookByHand(refusal('something_else'))

  expect(await screen.findByText('no indexer searches this kind of title')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Open indexer settings' })).not.toBeInTheDocument()
})

test('a role that cannot change indexers gets the reason without the link', async () => {
  await searchBookByHand(refusal('no_indexer_for_kind'), {}, { session: sessionFor('editor') })

  expect(await screen.findByText('no indexer searches this kind of title')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Open indexer settings' })).not.toBeInTheDocument()
})

test('a book has no availability editor, and still says what it waits for', async () => {
  stubHost({
    '/api/v1/library/audiobook/dune': audiobookTarget({
      availability: { available: false, dated: true, minimum: 'released', stages: ['released'] },
    }),
  })
  renderApp(<TargetPage itemKey="dune" owner="audiobook" />)

  expect(
    await screen.findByText('Not yet available: only a search you start can grab it.'),
  ).toBeInTheDocument()
  expect(screen.queryByText(/Minimum availability/)).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Minimum availability/ })).not.toBeInTheDocument()
})

test("a book's refused release says why and can still be grabbed by hand", async () => {
  const bodies: unknown[] = []
  await searchBookByHand(
    () =>
      Response.json([
        release('r2', {
          accepted: false,
          category: 'mismatch',
          reason: 'the release is abridged and this edition is not',
          title: 'Frank Herbert - Dune Abridged',
        }),
      ]),
    {
      '/api/v1/releases/grab': async (request: Request) => {
        bodies.push(await request.json())
        return Response.json({ detail: 'refused' }, { status: 409 })
      },
    },
  )

  const table = await screen.findByTestId('release-candidates')
  expect(table).toHaveTextContent('Not what was asked for')
  await userEvent.click(
    screen.getByRole('button', { name: 'Details for Frank Herbert - Dune Abridged' }),
  )
  expect(table).toHaveTextContent('the release is abridged and this edition is not')
  await userEvent.click(screen.getByRole('button', { name: 'Grab Frank Herbert - Dune Abridged' }))

  await waitFor(() => expect(bodies).toEqual([{ candidate: 'r2' }]))
})

test('an audiobook target page renders a square cover while a movie keeps 2:3', async () => {
  stubHost({
    '/api/v1/library/audiobook/dune': audiobookTarget({ poster: true }),
    '/api/v1/media-kinds': mediaKinds,
  })
  const first = renderApp(<TargetPage itemKey="dune" owner="audiobook" />)
  const bookPoster = (await screen.findByAltText('Dune')).parentElement
  await waitFor(() => expect(bookPoster?.className).toContain('aspect-square'))
  first.unmount()

  stubHost({
    '/api/v1/library/movie/arrival': {
      ...audiobookTarget({
        key: 'arrival',
        kind: 'movie',
        owner: 'movie',
        poster: true,
        target: 'movie/arrival',
        title: 'Arrival',
      }),
    },
    '/api/v1/media-kinds': mediaKinds,
  })
  renderApp(<TargetPage itemKey="arrival" owner="movie" />)
  const moviePoster = (await screen.findByAltText('Arrival')).parentElement
  expect(moviePoster?.className).toContain('aspect-[2/3]')
})
