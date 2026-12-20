import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { MessageKey } from '../i18n/catalog'
import { createI18n, type MessageValues } from '../i18n/i18n-context'
import { sourceLocale } from '../i18n/locales'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { ParsePage } from './parse-page'

/**
 * Route-level coverage of the parse tool.
 *
 * The page is exercised as an operator uses it: paste a name, read the answer,
 * then paste the ones that go wrong. Three answers have to stay visibly
 * different — a claim, a parse that claimed nothing, and no parse at all —
 * because collapsing the middle one into either of the others is the failure
 * that makes a parse tool useless. The request bodies are asserted where the
 * host's answer depends on them: a mode or a target scope that was quietly
 * dropped would still render a plausible reading.
 *
 * Copy is resolved through the same catalog the page renders from rather than
 * repeated as literals here, so an assertion is about this page's behaviour
 * instead of about the state of the extraction step.
 */

const source = createI18n(sourceLocale)

function label(key: MessageKey, values?: MessageValues): string {
  return source.t(key, values)
}

type Handler = (request: Request, url: URL) => Response | Promise<Response>

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      // Cloned on the way in: the assertions read bodies the client has already
      // handed to `fetch`, and a request body may only be consumed once.
      requests.push(request.clone())
      const url = new URL(request.url)
      const handler = handlers[url.pathname]
      if (handler === undefined)
        return Promise.resolve(Response.json({ detail: 'no' }, { status: 404 }))
      return Promise.resolve(handler(request, url))
    }),
  )
  return { requests }
}

function json(body: unknown, status = 200): Handler {
  return () => Response.json(body, { status })
}

/** The one request that matters to an assertion, with its body already read. */
async function sent(
  requests: readonly Request[],
  method: string,
  pathname: string,
): Promise<Record<string, unknown>> {
  const match = requests.find(
    (request) => request.method === method && new URL(request.url).pathname === pathname,
  )
  expect(match, `${method} ${pathname}`).toBeDefined()
  if (match === undefined) throw new Error(`${method} ${pathname} was never sent`)
  return (await match.json()) as Record<string, unknown>
}

const quality = {
  modifier: 'none',
  resolution: 1080,
  resolution_detection: 'name',
  revision: { is_repack: true, real: 0, version: 2 },
  source: 'webdl',
  source_detection: 'name',
}

const episodes = {
  absolute_numbers: [],
  air_date: null,
  daily_part: 0,
  is_full_season: false,
  is_mini_series: false,
  is_season_extra: false,
  is_special: false,
  is_split_episode: false,
  is_season_title: false,
  numbers: [4],
  season_part: 0,
  seasons: [2],
  special_absolute_numbers: [],
}

const interpretation = {
  all_titles: ['The Expanse'],
  edition: null,
  episodes,
  hardcoded_subs: 'KORSUB',
  imdb_id: null,
  languages: ['english'],
  normalized_title: 'the expanse',
  quality,
  release_group: 'GRP',
  release_hash: null,
  release_title: 'The Expanse S02E04 1080p WEB-DL REPACK KORSUB-GRP',
  subtitle_languages: ['korean'],
  title: 'The Expanse',
  title_without_year: 'The Expanse',
  tmdb_id: null,
  year: null,
}

// Real host keys, so the page is proved to name titles and keep the keys
// only in its marked diagnostic places.
const EXPANSE_KEY = 'series:v1:W1sidHZkYiIsIjI4MDYxOSJdXQ'
const EPISODE_KEY = 'item:v1:W1sidHZkYiIsIjI4MDYxOSJdLFsiZXBpc29kZSIsIjJ4NCJdXQ'
const EXPANSE = `tv/${EXPANSE_KEY}`

const expanse = {
  file_count: 1,
  item_count: 10,
  key: EXPANSE_KEY,
  kind: 'series',
  missing_count: 0,
  monitored: true,
  owner: 'tv',
  poster: false,
  target: EXPANSE,
  title: 'The Expanse',
  year: 2015,
}

function libraryPage(items: readonly unknown[]) {
  return { items, page: 1, page_size: 20, pages: 1, total: items.length }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('a pasted release title comes back with the reading the host used', async () => {
  const { requests } = stubHost({
    '/api/v1/resolve': json({
      claims: [],
      input: interpretation.release_title,
      mode: 'name',
      neutral_interpretations: [interpretation],
    }),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<ParsePage />, { initialPath: '/system/parse' })

  // The router mounts asynchronously, so the form is awaited rather than
  // assumed to be in the document on the tick after `render`.
  await screen.findByText(label('parse.title'))

  await user.type(screen.getByLabelText(label('parse.input.name')), 'The Expanse S02E04')
  await user.click(screen.getByRole('button', { name: label('parse.submit') }))

  const readings = await screen.findByTestId('parse-readings')
  expect(readings).toHaveTextContent(label('parse.reading.nth', { index: 1 }))
  expect(readings).toHaveTextContent('The Expanse')
  expect(readings).toHaveTextContent('webdl')
  expect(readings).toHaveTextContent('1080')
  expect(readings).toHaveTextContent(label('parse.revision', { real: 0, version: 2 }))
  expect(readings).toHaveTextContent(label('parse.flag.repack'))
  // The tag itself, not a yes/no: a boolean would lose which tag was read.
  expect(readings).toHaveTextContent('KORSUB')
  expect(readings).toHaveTextContent('Korean')
  // Zero parts means the whole pack, which is a fact rather than a gap.
  expect(readings).toHaveTextContent(label('parse.part.whole'))
  // Found facts lead; empty ones are listed apart, folded until asked for.
  const empty = within(readings)
    .getByText(/fields? (was|were) empty/)
    .closest('details')
  expect(empty).not.toHaveAttribute('open')
  expect(empty).toHaveTextContent(label('parse.field.edition'))
  expect(empty).toHaveTextContent(label('common.none'))
  const found = readings.querySelector('dl') as HTMLElement
  expect(found).toHaveTextContent('GRP')
  expect(found).not.toHaveTextContent(label('parse.field.edition'))
  // The title parsed, but no stored target claimed it. Keep that library
  // answer distinct from a title the parser could not read at all.
  expect(screen.getByText(label('parse.claims.none.title'))).toBeInTheDocument()
  expect(screen.getByTestId('parse-unclaimed')).toBeInTheDocument()
  expect(screen.queryByTestId('parse-unparsed')).not.toBeInTheDocument()
  expect(screen.queryByText(label('parse.unparsed.title'))).not.toBeInTheDocument()

  const body = await sent(requests, 'POST', '/api/v1/resolve')
  expect(body).toMatchObject({ input: 'The Expanse S02E04', targets: [] })

  await expectNoAccessibilityViolations(container)
})

test('a title that resolves against a stored target names the target and the items it claimed', async () => {
  const { requests } = stubHost({
    '/api/v1/library': json(libraryPage([expanse])),
    '/api/v1/resolve': json({
      claims: [
        {
          interpretation,
          item_labels: ['S02E04'],
          items: [EPISODE_KEY],
          target: EXPANSE,
          title: 'The Expanse',
        },
      ],
      input: interpretation.release_title,
      mode: 'name',
      neutral_interpretations: [interpretation],
    }),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<ParsePage />, { initialPath: '/system/parse' })

  // The router mounts asynchronously, so the form is awaited rather than
  // assumed to be in the document on the tick after `render`.
  await screen.findByText(label('parse.title'))

  await user.type(screen.getByLabelText(label('parse.input.name')), interpretation.release_title)

  // Scoping the question is what makes "why did this not land on that series"
  // answerable, so the chosen target has to reach the host.
  await user.type(screen.getByLabelText(label('parse.scope')), 'Expanse')
  await user.click(await screen.findByRole('option', { name: /The Expanse/ }))
  const chosen = screen.getByTestId('parse-scope-chosen')
  expect(chosen).toHaveTextContent('The Expanse (2015)')
  expect(chosen).toHaveTextContent(EXPANSE)
  expect(
    within(chosen).getByRole('button', { name: 'Stop asking about The Expanse (2015)' }),
  ).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: label('parse.submit') }))

  const claims = await screen.findByTestId('parse-claims')
  expect(claims).toHaveTextContent(label('parse.claims.count', { count: 1 }))
  const claim = within(claims).getByTestId(`parse-claim-${EXPANSE}`)
  // Titles first; the keys stay beside them on this diagnostic page.
  expect(claim).toHaveTextContent('The Expanse')
  expect(claim).toHaveTextContent('S02E04')
  expect(claim).toHaveTextContent(EXPANSE)
  expect(claim).toHaveTextContent(EPISODE_KEY)
  expect(screen.queryByTestId('parse-unclaimed')).not.toBeInTheDocument()
  expect(screen.queryByTestId('parse-unparsed')).not.toBeInTheDocument()

  const body = await sent(requests, 'POST', '/api/v1/resolve')
  expect(body).toMatchObject({
    input: interpretation.release_title,
    targets: [EXPANSE],
  })

  await expectNoAccessibilityViolations(container)
})

test('a title the host could not read at all is a different answer from one that matched nothing', async () => {
  stubHost({
    '/api/v1/resolve': json({
      claims: [],
      input: '????',
      mode: 'name',
      neutral_interpretations: [],
    }),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<ParsePage />, { initialPath: '/system/parse' })

  // The router mounts asynchronously, so the form is awaited rather than
  // assumed to be in the document on the tick after `render`.
  await screen.findByText(label('parse.title'))

  await user.type(screen.getByLabelText(label('parse.input.name')), '????')
  await user.click(screen.getByRole('button', { name: label('parse.submit') }))

  expect(await screen.findByText(label('parse.unparsed.title'))).toBeInTheDocument()
  expect(screen.getByTestId('parse-unparsed')).toBeInTheDocument()
  // Neither the claim wording nor a reading block: there was nothing to claim
  // with, so offering an empty one would read as "your library is the problem".
  expect(screen.queryByTestId('parse-unclaimed')).not.toBeInTheDocument()
  expect(screen.queryByText(label('parse.claims.none.title'))).not.toBeInTheDocument()
  expect(screen.queryByTestId('parse-readings')).not.toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

test('Enter in the title keeps focus there while the host reads, and asks only once', async () => {
  let answer: () => void = () => undefined
  const { requests } = stubHost({
    '/api/v1/resolve': () =>
      new Promise<Response>((resolve) => {
        answer = () =>
          resolve(
            Response.json({ claims: [], input: '????', mode: 'name', neutral_interpretations: [] }),
          )
      }),
  })
  const user = userEvent.setup()
  renderApp(<ParsePage />, { initialPath: '/system/parse' })
  await screen.findByText(label('parse.title'))
  const resolves = () =>
    requests.filter((request) => new URL(request.url).pathname === '/api/v1/resolve')

  const field = screen.getByLabelText(label('parse.input.name'))
  await user.type(field, '????{Enter}')
  expect(await screen.findByRole('button', { name: label('parse.submitting') })).toHaveAttribute(
    'aria-disabled',
    'true',
  )
  // Read-only, not disabled: the field keeps focus, and Enter again
  // sends nothing while the first answer is out.
  expect(field).toHaveFocus()
  expect(field).toHaveAttribute('readonly')
  await user.keyboard('{Enter}')
  expect(resolves()).toHaveLength(1)

  answer()
  expect(await screen.findByText(label('parse.unparsed.title'))).toBeInTheDocument()
  expect(field).toHaveFocus()
  expect(field).not.toHaveAttribute('readonly')
  expect(resolves()).toHaveLength(1)
})

test('a path is asked of the path route and labelled as a path throughout', async () => {
  const path = '/downloads/The.Expanse.S02/The.Expanse.S02E04.1080p.WEB-DL-GRP.mkv'
  const { requests } = stubHost({
    '/api/v1/resolve-path': json({
      claims: [
        {
          interpretation,
          item_labels: ['S02E04'],
          items: [EPISODE_KEY],
          target: EXPANSE,
          title: 'The Expanse',
        },
      ],
      input: path,
      mode: 'path',
      neutral_interpretations: [interpretation],
    }),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<ParsePage />, { initialPath: '/system/parse' })

  // The router mounts asynchronously, so the form is awaited rather than
  // assumed to be in the document on the tick after `render`.
  await screen.findByText(label('parse.title'))

  await user.click(screen.getByRole('radio', { name: label('parse.mode.path') }))
  // The field renames itself, so the reader is never typing a path under a
  // label that says "release title".
  await user.type(screen.getByLabelText(label('parse.input.path')), path)
  await user.click(screen.getByRole('button', { name: label('parse.submit') }))

  const answer = await screen.findByTestId('parse-answer')
  expect(answer).toHaveTextContent(label('parse.answer.mode.path'))
  expect(within(answer).getByTestId(`parse-claim-${EXPANSE}`)).toBeInTheDocument()

  const body = await sent(requests, 'POST', '/api/v1/resolve-path')
  expect(body).toMatchObject({ input: path, targets: [] })
  expect(requests.some((request) => new URL(request.url).pathname === '/api/v1/resolve')).toBe(
    false,
  )

  await expectNoAccessibilityViolations(container)
})

test('switching mode starts the field and the answer afresh', async () => {
  stubHost({
    '/api/v1/resolve': json({
      claims: [],
      input: interpretation.release_title,
      mode: 'name',
      neutral_interpretations: [interpretation],
    }),
  })
  const user = userEvent.setup()
  renderApp(<ParsePage />, { initialPath: '/system/parse' })
  await screen.findByText(label('parse.title'))

  await user.type(screen.getByLabelText(label('parse.input.name')), interpretation.release_title)
  await user.click(screen.getByRole('button', { name: label('parse.submit') }))
  expect(await screen.findByTestId('parse-answer')).toBeInTheDocument()
  await user.click(screen.getByRole('radio', { name: label('parse.mode.path') }))
  // A release title, or its answer, is not left sitting under "path".
  expect(screen.getByLabelText(label('parse.input.path'))).toHaveValue('')
  expect(screen.queryByTestId('parse-answer')).toBeNull()
})

test('removing a chosen target keeps focus on the list, then on the search field', async () => {
  // Each chosen target's Remove goes with it.
  const ceres = { ...expanse, key: 'ceres', target: 'tv/ceres', title: 'Ceres', year: null }
  stubHost({ '/api/v1/library': json(libraryPage([expanse, ceres])) })
  const user = userEvent.setup()
  renderApp(<ParsePage />, { initialPath: '/system/parse' })
  await screen.findByText(label('parse.title'))

  const scope = screen.getByLabelText(label('parse.scope'))
  await user.type(scope, 'e')
  await user.click(await screen.findByRole('option', { name: /The Expanse/ }))
  await user.type(scope, 'e')
  await user.click(await screen.findByRole('option', { name: /Ceres/ }))

  await user.click(screen.getByRole('button', { name: 'Stop asking about The Expanse (2015)' }))
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'Stop asking about Ceres' })).toHaveFocus(),
  )
  await user.keyboard('{Enter}')
  expect(screen.queryByTestId('parse-scope-chosen')).toBeNull()
  await waitFor(() => expect(scope).toHaveFocus())
})
