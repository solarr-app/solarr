/**
 * A household for the Requester checks: made-up titles from stubbed sources on
 * loopback, accounts, and requests in every state the pages can show.
 *
 * Everything goes through the host's own API. Titles come from a stubbed TMDB,
 * TVmaze and Audible; posters from a stubbed image host over TLS, which the
 * host trusts through the certificate tools/ui_verify.py makes; downloads and
 * searches from a stubbed Newznab indexer and SABnzbd. Files are brought in by
 * manual import.
 */

import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { createServer as createTlsServer } from 'node:https'

import { admin, stack } from './journeys.mjs'
import { open } from './quality.mjs'

export const PASSWORD = 'verify-household-password'

/** The search word and the title id the stubbed sources fail on. */
export const UNAVAILABLE_TERM = 'offline'
export const UNAVAILABLE_ID = 999999
/** The host answers 503 for those two and for nothing else these checks do. */
export const UNAVAILABLE_READ = new RegExp(
  `/api/v1/requests/(search\\?.*term=${UNAVAILABLE_TERM}|titles/movie/tmdb/${UNAVAILABLE_ID})`,
)

const DAY = 86_400_000
const day = (offset) => new Date(Date.now() + offset * DAY).toISOString().slice(0, 10)

/** Movies by TMDB id: title, days until its digital release, poster hue. */
export const MOVIES = {
  lighthouse: [201, 'The Lighthouse Keeper', -12, 205],
  paper: [202, 'Paper Harbour', -9, 25],
  summer: [203, 'Second Summer', 9, 45],
  ferry: [204, 'Night Ferry', -25, 255],
  orchard: [205, 'The Quiet Orchard', -4, 110],
  meridian: [206, 'Glass Meridian', -90, 185],
  copper: [207, 'Copper Valley', -2, 15],
  dawn: [208, 'Harbour at Dawn', -200, 335],
  lights: [209, 'Harbour Lights', -6, 225],
  blue: [210, 'Blue Hour', -8, 270],
  // Both dated in the coming week: what sam's calendar must not show, one
  // asked for by somebody else and one only held.
  lantern: [211, 'Lantern Street', 2, 70],
  tin: [212, 'Tin Roof', 3, 130],
}

/** A season as `[episodes, days of the first, days between]`. */
const SERIES = {
  tidewater: [101, 'Tidewater', 165, [[10, -900, 7], [10, -560, 7], [8, -300, 7], [8, -150, 7], [8, -28, 7]]],
  coast: [102, 'Morning Coast', 35, [[8, -420, 7], [8, -16, 7]]],
  house: [103, 'High Tide House', 300, [[6, -500, 7]]],
  tables: [104, 'Tide Tables', 135, [[6, -60, 7]]],
}

export const BOOKS = {
  salt: ['B0SALTROAD', 'The Salt Road', -8, 30],
  tide: ['B0LONGTIDE', 'The Long Tide', -40, 195],
}

/** A series TMDB lists and no series source knows: it can be read about, not asked for. */
export const UNLISTED_SHOW = { kind: 'series', namespace: 'tmdb', value: '301', title: 'Far Shore' }
export const TRAILER_ID = 'verifyTrail'
export const PERSON_ID = '501'
export const PERSON_NAME = 'Clara Vance'
export const DIRECTOR_ID = '502'
export const DIRECTOR_NAME = 'Owen Hale'

export const movie = (name) => ({ kind: 'movie', namespace: 'tmdb', value: String(MOVIES[name][0]) })
export const show = (name) => ({ kind: 'series', namespace: 'tvmaze', value: String(SERIES[name][0]) })
export const book = (name) => ({ kind: 'audiobook', namespace: 'audible', value: `com:${BOOKS[name][0]}` })
export const titlePath = ({ kind, namespace, value }) =>
  `/discover/${kind}/${namespace}/${encodeURIComponent(value)}`

const OVERVIEW = 'A story made up for this browser check: a small town, a long winter and a promise kept late.'

/** One poster per title, drawn by the browser: a plain composition and the title. */
async function posters(page) {
  const titles = [
    ...Object.values(MOVIES).map(([id, title, , hue]) => [String(id), title, hue]),
    ...Object.values(SERIES).map(([id, title, hue]) => [String(id), title, hue]),
    ...Object.values(BOOKS).map(([asin, title, , hue]) => [asin, title, hue]),
  ]
  const tool = await page.context().newPage()
  await tool.setViewportSize({ width: 400, height: 600 })
  const drawn = new Map()
  for (const [id, title, hue] of titles) {
    await tool.setContent(`<body style="margin:0;width:400px;height:600px;overflow:hidden;
      font-family:Georgia,serif;color:#fff;background:linear-gradient(165deg,hsl(${hue} 45% 42%),hsl(${(hue + 40) % 360} 55% 14%))">
      <div style="position:absolute;top:90px;left:110px;width:180px;height:180px;border-radius:50%;background:hsl(${hue} 70% 78%);opacity:.85"></div>
      <div style="position:absolute;top:300px;left:-60px;width:520px;height:220px;border-radius:50%;background:hsl(${hue} 40% 12%);opacity:.75"></div>
      <div style="position:absolute;bottom:40px;left:30px;right:30px;font-size:44px;line-height:1.1;text-align:center">${title}</div></body>`)
    drawn.set(id, await tool.screenshot())
  }
  // One wide picture for every title that has one, light enough to hide words laid on it.
  await tool.setViewportSize({ width: 1280, height: 720 })
  await tool.setContent(`<body style="margin:0;width:1280px;height:720px;overflow:hidden;background:linear-gradient(150deg,#f4d9a8,#2f6f8f)">
    <div style="position:absolute;top:120px;left:820px;width:240px;height:240px;border-radius:50%;background:#fff6e0"></div>
    <div style="position:absolute;top:420px;left:-100px;width:1500px;height:600px;border-radius:50%;background:#173445"></div></body>`)
  drawn.set('wide', await tool.screenshot())
  await tool.setViewportSize({ width: 342, height: 513 })
  await tool.setContent(`<body style="margin:0;width:342px;height:513px;overflow:hidden;display:flex;align-items:center;justify-content:center;
    font-family:Georgia,serif;color:#fff;background:linear-gradient(160deg,#3b5875,#182430)">
    <div style="width:160px;height:160px;border-radius:999px;background:#dbe7f3;color:#182430;display:flex;align-items:center;justify-content:center;font-size:64px;font-weight:700">CV</div></body>`)
  drawn.set(`person-${PERSON_ID}`, await tool.screenshot())
  await tool.close()
  return drawn
}

async function listen(server) {
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  // The run ends the process; a stub must not keep it alive.
  server.unref()
  return server.address().port
}

/** TMDB, TVmaze and Audible in one server, and their image host over TLS. */
async function sources(drawn) {
  const { WEB_VERIFY_TLS_CERT: cert, WEB_VERIFY_TLS_KEY: key } = process.env
  if (!cert || !key) throw new Error('the requester checks need WEB_VERIFY_TLS_CERT and WEB_VERIFY_TLS_KEY')
  const images = createTlsServer({ cert: readFileSync(cert), key: readFileSync(key) }, (request, response) => {
    const body = drawn.get(request.url.replace(/^\/|\.png$/g, ''))
    response.writeHead(body ? 200 : 404, { 'Content-Type': 'image/png' })
    response.end(body ?? '')
  })
  const image = `https://127.0.0.1:${await listen(images)}`
  const poster = (id) => `${image}/${id}.png`

  const tmdbMovie = ([id, title, offset]) => ({
    id,
    title,
    original_title: title,
    original_language: 'en',
    release_date: day(offset),
    overview: OVERVIEW,
    poster_path: `/${id}.png`,
    runtime: 104,
    status: offset > 0 ? 'Post Production' : 'Released',
    genres: [{ name: 'Drama' }, { name: 'Mystery' }],
    vote_average: 7.3,
    vote_count: 120,
    release_dates: { results: [{ iso_3166_1: 'US', release_dates: [{ type: 4, release_date: day(offset) }] }] },
    external_ids: {},
    // One film with all a title page can show.
    ...(id === MOVIES.lights[0]
      ? {
          backdrop_path: '/wide.png',
          belongs_to_collection: { id: 900, name: 'Harbour Collection' },
          budget: 45000000,
          credits: {
            cast: [
              {
                character: 'Mara',
                id: Number(PERSON_ID),
                name: PERSON_NAME,
                order: 0,
                profile_path: `/person-${PERSON_ID}.png`,
              },
            ],
            crew: [
              {
                id: Number(DIRECTOR_ID),
                job: 'Director',
                name: DIRECTOR_NAME,
              },
            ],
          },
          external_ids: { imdb_id: 'tt1000209' },
          homepage: 'https://example.invalid/harbour-lights',
          production_companies: [{ name: 'Verify Pictures' }],
          recommendations: {
            results: [
              tmdbSummary(MOVIES.paper),
              tmdbSummary(MOVIES.lighthouse),
              tmdbSummary(MOVIES.summer),
              tmdbSummary(MOVIES.ferry),
              tmdbSummary(MOVIES.orchard),
              tmdbSummary(MOVIES.copper),
              tmdbSummary(MOVIES.dawn),
              tmdbSummary(MOVIES.blue),
              tmdbSummary(MOVIES.lantern),
              tmdbSummary(MOVIES.tin),
            ],
          },
          revenue: 128000000,
          similar: {
            results: [tmdbSummary(MOVIES.meridian)],
          },
          tagline: 'Every beacon tells a story.',
          videos: { results: [{ site: 'YouTube', type: 'Trailer', key: TRAILER_ID }] },
          release_dates: {
            results: [{
              iso_3166_1: 'US',
              release_dates: [
                { type: 3, release_date: day(offset - 60), certification: 'PG-13' },
                { type: 4, release_date: day(offset) },
                { type: 5, release_date: day(400) },
              ],
            }],
          },
        }
      : {}),
  })
  const tmdbSummary = ([id, title, offset]) => ({
    id,
    title,
    original_title: title,
    original_language: 'en',
    release_date: day(offset),
    overview: OVERVIEW,
    poster_path: `/${id}.png`,
    vote_average: 7.3,
    vote_count: 120,
  })
  const tvShow = ([id, name, , seasons]) => ({
    id,
    name,
    type: 'Scripted',
    language: 'English',
    genres: ['Drama'],
    status: seasons.some(([count, first, every]) => first + (count - 1) * every > 0) ? 'Running' : 'Ended',
    premiered: day(seasons[0][1]),
    summary: OVERVIEW,
    averageRuntime: 48,
    rating: { average: 8.1 },
    image: { original: poster(id) },
    externals: {},
  })
  const episodes = ([id, , , seasons]) =>
    seasons.flatMap(([count, first, every], season) =>
      Array.from({ length: count }, (_, index) => ({
        id: id * 1000 + season * 100 + index,
        season: season + 1,
        number: index + 1,
        name: `Chapter ${index + 1}`,
        airdate: day(first + index * every),
        runtime: 48,
        summary: index % 3 === 2 ? null : OVERVIEW,
        image: index % 4 === 3 ? null : { medium: `${image}/wide.png` },
      })),
    )
  const product = ([asin, title, offset]) => ({
    asin,
    title,
    authors: [{ name: 'Rowan Ashby' }],
    narrators: [{ name: 'Ellis Marlowe' }],
    format_type: 'unabridged',
    language: 'english',
    release_date: day(offset),
    runtime_length_min: 640,
    content_delivery_type: 'MultiPartBook',
    publisher_summary: OVERVIEW,
    product_images: { 500: poster(asin) },
  })
  const named = (rows, term) => rows.filter((row) => row[1].toLowerCase().includes(term.toLowerCase()))

  const api = createServer((request, response) => {
    const url = new URL(request.url, 'http://stub')
    const path = url.pathname
    const answer = (body, status = body === undefined ? 404 : 200) => {
      response.writeHead(status, { 'Content-Type': 'application/json' })
      response.end(JSON.stringify(body ?? {}))
    }
    const term = url.searchParams.get('query') ?? url.searchParams.get('q') ?? url.searchParams.get('keywords') ?? ''
    if (term === UNAVAILABLE_TERM || path === `/tmdb/movie/${UNAVAILABLE_ID}`) return answer({}, 503)
    if (path === '/tmdb/search/movie') return answer({ results: named(Object.values(MOVIES), term).map(tmdbMovie) })
    if (path === `/tmdb/tv/${UNLISTED_SHOW.value}`) {
      return answer({
        id: Number(UNLISTED_SHOW.value),
        name: UNLISTED_SHOW.title,
        first_air_date: day(200),
        overview: OVERVIEW,
        backdrop_path: '/wide.png',
        genres: [{ name: 'Drama' }],
        external_ids: {},
        videos: { results: [{ site: 'YouTube', type: 'Trailer', key: TRAILER_ID }] },
      })
    }
    // The discovery feeds: what is out, or for the coming ones what is not.
    if (/^\/tmdb\/(trending\/tv|tv\/|discover\/tv)/.test(path)) {
      return answer({ page: 1, total_pages: 1, results: [] })
    }
    if (/^\/tmdb\/(trending\/movie\/week|movie\/(popular|top_rated)|discover\/movie)$/.test(path)) {
      const isComing = path.endsWith('discover/movie')
      const rows = Object.values(MOVIES).filter(([, , offset]) => (offset > 0) === isComing)
      return answer({ page: 1, total_pages: 1, results: rows.map(tmdbMovie) })
    }
    if (path === '/tmdb/collection/900') {
      return answer({
        id: 900,
        name: 'Harbour Collection',
        overview: 'Stories along the winter coast.',
        parts: [tmdbSummary(MOVIES.dawn), tmdbSummary(MOVIES.lights)],
      })
    }
    if (path === `/tmdb/person/${PERSON_ID}`) {
      return answer({
        biography:
          'Clara Vance is a fictional actress created for this browser verification run. '.repeat(6).trim(),
        birthday: '1988-04-12',
        combined_credits: {
          cast: [
            { ...tmdbSummary(MOVIES.lights), character: 'Mara', media_type: 'movie', popularity: 80 },
            { ...tmdbSummary(MOVIES.dawn), character: 'Helena', media_type: 'movie', popularity: 60 },
          ],
          crew: [],
        },
        external_ids: { imdb_id: 'nm0000501' },
        id: Number(PERSON_ID),
        known_for_department: 'Acting',
        name: PERSON_NAME,
        place_of_birth: 'Portland, Maine',
        profile_path: `/person-${PERSON_ID}.png`,
      })
    }
    if (path === `/tmdb/person/${DIRECTOR_ID}`) {
      return answer({
        biography: 'Owen Hale directs coastal dramas.',
        combined_credits: {
          cast: [],
          crew: [{ ...tmdbSummary(MOVIES.lights), job: 'Director', media_type: 'movie', popularity: 75 }],
        },
        external_ids: { imdb_id: 'nm0000502' },
        id: Number(DIRECTOR_ID),
        known_for_department: 'Directing',
        name: DIRECTOR_NAME,
      })
    }
    if (path.startsWith('/tmdb/movie/')) {
      const row = Object.values(MOVIES).find(([id]) => path === `/tmdb/movie/${id}`)
      return answer(row && tmdbMovie(row))
    }
    if (path === '/tvmaze/search/shows') {
      return answer(named(Object.values(SERIES), term).map((row) => ({ show: tvShow(row) })))
    }
    if (path.startsWith('/tvmaze/shows/')) {
      const row = Object.values(SERIES).find(([id]) => path === `/tvmaze/shows/${id}`)
      return answer(row && { ...tvShow(row), _embedded: { episodes: episodes(row), akas: [] } })
    }
    if (path === '/audible/1.0/catalog/products') {
      // Audible refuses a sort it does not know, which hides the media type from a feed.
      const sorts = ['-ReleaseDate', 'AvgRating', 'BestSellers', 'Relevance']
      if (!sorts.includes(url.searchParams.get('products_sort_by'))) return answer({}, 400)
      const asinsParam = url.searchParams.get('asins')
      if (asinsParam) {
        const wanted = new Set(asinsParam.split(','))
        return answer({ products: Object.values(BOOKS).filter(([asin]) => wanted.has(asin)).map(product) })
      }
      const author = url.searchParams.get('author')
      if (author) {
        return answer({ products: author === 'Rowan Ashby' ? Object.values(BOOKS).map(product) : [] })
      }
      const narrator = url.searchParams.get('narrator')
      if (narrator) {
        return answer({ products: narrator === 'Ellis Marlowe' ? Object.values(BOOKS).map(product) : [] })
      }
      return answer({ products: named(Object.values(BOOKS), term).map(product) })
    }
    if (path.endsWith('/sims')) {
      return answer({ products: [] })
    }
    const row = Object.values(BOOKS).find(([asin]) => path === `/audible/1.0/catalog/products/${asin}`)
    return answer(row && { product: product(row) })
  })
  return { api: `http://127.0.0.1:${await listen(api)}`, image }
}

/** A Newznab indexer with one release, which can be made to keep a search waiting. */
async function indexer() {
  const holding = { term: null, waiting: [] }
  const posted = new Date(Date.now() - DAY).toUTCString()
  let url = ''
  const server = createServer((request, response) => {
    const query = new URL(request.url, 'http://stub').searchParams
    const feed = (titles) => {
      const items = titles.map((title) => `<item><title>${title}</title><guid>${url}/nzb/1</guid>
        <link>${url}/nzb/1</link><pubDate>${posted}</pubDate>
        <enclosure url="${url}/nzb/1" length="8000000000" type="application/x-nzb"/>
        <newznab:attr name="category" value="2040"/></item>`)
      response.writeHead(200, { 'Content-Type': 'application/xml' })
      response.end(`<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/"><channel>${items.join('')}</channel></rss>`)
    }
    if (query.get('t') === 'caps') {
      response.writeHead(200, { 'Content-Type': 'application/xml' })
      response.end('<caps><searching><search available="yes"/></searching></caps>')
      return
    }
    const term = query.get('q') ?? ''
    if (holding.term !== null && term.includes(holding.term)) {
      holding.waiting.push(() => feed([]))
      return
    }
    const year = day(MOVIES.ferry[2]).slice(0, 4)
    feed(term.includes('Night Ferry') ? [`Night.Ferry.${year}.1080p.WEB-DL.H.264-VERIFY`] : [])
  })
  url = `http://127.0.0.1:${await listen(server)}`
  return {
    url,
    hold(term) {
      holding.term = term
    },
    release() {
      holding.term = null
      for (const answer of holding.waiting.splice(0)) answer()
    },
  }
}

/** A SABnzbd that keeps whatever it is given half downloaded. */
async function downloadClient() {
  const added = []
  const server = createServer((request, response) => {
    const query = new URL(request.url, 'http://stub').searchParams
    const mode = query.get('mode')
    const slots = added.map((name) => ({
      nzo_id: 'SABnzbd_nzo_verify', filename: name, status: 'Downloading', cat: 'solarr',
      percentage: '50', mb: '7600', mbleft: '3800', timeleft: '0:20:00',
    }))
    if (mode === 'addurl') added.push(query.get('nzbname'))
    const body = {
      addurl: { status: true, nzo_ids: ['SABnzbd_nzo_verify'] },
      get_cats: { categories: ['*', 'solarr'] },
      get_files: { files: [] },
      history: { history: { slots: [] } },
      queue: { queue: { paused: false, slots } },
      version: { version: '4.3.0' },
    }[mode] ?? { status: true }
    response.writeHead(200, { 'Content-Type': 'application/json' })
    response.end(JSON.stringify(body))
  })
  return `http://127.0.0.1:${await listen(server)}`
}

/** A member of the household's own session, apart from the browser's. */
export async function sessionOf(username) {
  const headers = { 'Content-Type': 'application/json', Origin: stack.solarr }
  const signedIn = await fetch(`${stack.solarr}/api/v1/session`, {
    method: 'POST',
    headers,
    body: JSON.stringify({ username, password: PASSWORD }),
  })
  if (!signedIn.ok) throw new Error(`${username} could not sign in: ${signedIn.status}`)
  const Cookie = signedIn.headers.get('set-cookie').split(';')[0]
  return async function send(method, path, body) {
    const answer = await fetch(`${stack.solarr}/api/v1${path}`, {
      method,
      headers: { ...headers, Cookie },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    if (!answer.ok) throw new Error(`${username} ${method} ${path} answered ${answer.status}: ${await answer.text()}`)
    return answer.json()
  }
}

async function until(what, ready, ms = 40_000) {
  const end = Date.now() + ms
  for (;;) {
    const found = await ready()
    if (found) return found
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`)
    await new Promise((resolve) => setTimeout(resolve, 200))
  }
}

async function build(page) {
  const library = process.env.WEB_VERIFY_LIBRARY
  if (!library) throw new Error('the requester checks need WEB_VERIFY_LIBRARY')
  // Requests start off; turn them on through Settings → Household → Requests by keyboard.
  await open(page, `${stack.solarr}/settings/requests`)
  const toggle = page.getByRole('checkbox', { name: 'Household requests', exact: true })
  await toggle.waitFor()
  if (await toggle.isChecked()) throw new Error('requests start switched on')
  await toggle.focus()
  await page.keyboard.press('Space')
  const save = page.getByRole('main').getByRole('button', { name: 'Save', exact: true })
  await save.focus()
  await page.keyboard.press('Enter')
  await page.getByText('Setting saved.', { exact: true }).first().waitFor()
  await page.locator('#destinations').waitFor()

  const source = await sources(await posters(page))
  const newznab = await indexer()
  const sabnzbd = await downloadClient()

  // Only the stubs answer: nothing leaves this machine.
  for (const provider of await admin('GET', '/metadata-providers')) {
    await admin('DELETE', `/metadata-providers/${provider.key}`)
  }
  await admin('PUT', '/media-kinds/audiobook', { enabled: true })
  for (const provider of await admin('GET', '/metadata-providers')) {
    await admin('DELETE', `/metadata-providers/${provider.key}`)
  }
  const provider = (name, plugin, configuration) =>
    admin('POST', '/metadata-providers', {
      key: `verify-${plugin}`,
      name,
      plugin_id: `org.solarr.${plugin}`,
      config_schema_version: 1,
      configuration,
    })
  await provider('TMDB', 'tmdb', {
    api_key: 'unused',
    base_url: `${source.api}/tmdb`,
    image_base_url: source.image,
  })
  await provider('TVmaze', 'tvmaze', { base_url: `${source.api}/tvmaze` })
  await provider('Audible', 'audible', { region: 'com', base_url: `${source.api}/audible` })
  await admin('POST', '/indexers', {
    name: 'Verify Newznab',
    plugin_id: 'org.solarr.newznab',
    configuration: { url: newznab.url, api_key: 'unused', timeout: '90' },
  })
  await admin('POST', '/download-clients', {
    name: 'Verify SABnzbd',
    plugin_id: 'org.solarr.sabnzbd',
    configuration: { url: sabnzbd, api_key: 'unused', category: 'solarr' },
  })

  const folders = {}
  for (const [name, label] of [['movie', 'Movies'], ['series', 'TV'], ['anime', 'Anime'], ['audiobook', 'Audiobooks']]) {
    const path = `${library}/${label}`
    mkdirSync(path, { recursive: true })
    await admin('POST', '/root-folders', { path, name: label })
    folders[name] = path
  }
  // A fresh host has no video profile; switching audiobooks on brought theirs.
  const video = (await admin('POST', '/quality-profiles', {
    name: 'HD-1080p',
    domain: 'video',
    groups: [['webdl-1080p'], ['bluray-1080p']],
  })).key
  const audio = (await admin('GET', '/quality-profiles')).find((one) => one.name === 'Any Audiobook').key
  const defaults = {
    movie: { kind: 'movie', root_folder_key: folders.movie, profile_key: video },
    series: { kind: 'series', root_folder_key: folders.series, profile_key: video },
    audiobook: { kind: 'audiobook', root_folder_key: folders.audiobook, profile_key: audio },
  }
  for (const value of Object.values(defaults)) await admin('PUT', '/requests/defaults', value)
  await admin('PUT', '/requests/defaults', { ...defaults.series, variant: 'anime', root_folder_key: folders.anime })

  const allowances = (movies, seasons, books) => [
    { kind: 'movie', allowed: true, weekly_limit: movies },
    { kind: 'series', allowed: true, weekly_limit: seasons },
    { kind: 'audiobook', allowed: true, weekly_limit: books },
  ]
  const account = (username, role, requests) =>
    admin('POST', '/users', { username, password: PASSWORD, role, ...(requests ? { requests } : {}) })
  await account('alex', 'admin')
  await account('sam', 'requester', allowances(10, 5, 5))
  await account('robin', 'requester', allowances(1, 3, 5))
  await account('morgan', 'viewer')

  const sam = await sessionOf('sam')
  const robin = await sessionOf('robin')
  const seasons = async (who, name) => {
    const title = show(name)
    const read = await who('GET', `/requests/titles/series/tvmaze/${title.value}`)
    return read.parts.map((part) => part.key)
  }
  const tidewater = await seasons(sam, 'tidewater')
  const coast = await seasons(sam, 'coast')

  await robin('POST', '/requests', movie('lantern'))
  await robin('POST', '/requests', { ...show('tidewater'), parts: [tidewater[0]] })
  for (const name of ['lighthouse', 'paper', 'summer', 'ferry', 'orchard', 'meridian']) {
    await sam('POST', '/requests', movie(name))
  }
  await sam('POST', '/requests', { ...show('tidewater'), parts: [tidewater[2]] })
  await sam('POST', '/requests', { ...show('coast'), parts: coast })
  await sam('POST', '/requests', book('salt'))

  const held = async (title) => {
    const rows = (await admin('GET', '/library?page_size=200')).items
    const row = rows.find((one) => one.title === title)
    if (!row) throw new Error(`${title} is not in the library`)
    return row
  }
  const add = async ({ kind, namespace, value }) =>
    admin('POST', '/library', {
      kind,
      namespace,
      id: value,
      root_folder: folders[kind],
      profile: defaults[kind].profile_key,
      monitored: false,
    })

  /** Bring in a file for a movie, or for the episodes `[season, numbers]` picks. */
  async function give(title, picks) {
    const row = await held(title)
    const detail = await admin('GET', `/library/${row.owner}/${row.key}`)
    const keys = picks === undefined
      ? [detail.items[0].key]
      : picks.flatMap(([season, count]) =>
          Array.from({ length: count }, (_, index) => {
            const wanted = `s${String(season).padStart(2, '0')}e${String(index + 1).padStart(2, '0')}`
            const item = detail.items.find((one) => one.key.toLowerCase().includes(wanted) || one.label.toLowerCase() === wanted)
            if (!item) throw new Error(`${title} has no ${wanted}: ${JSON.stringify(detail.items.slice(0, 3))}`)
            return item.key
          }),
        )
    const folder = `${library}/incoming/${row.key}`.replaceAll(':', '-')
    mkdirSync(folder, { recursive: true })
    const files = keys.map((key) => {
      const name = picks === undefined ? title : `${title}.${key}`
      const path = `${name.replaceAll(/[^\w]+/g, '.')}.1080p.WEB-DL.mkv`
      writeFileSync(`${folder}/${path}`, `made up bytes of ${title} ${key}`)
      return { path, target: `${row.owner}/${row.key}`, item_keys: [key] }
    })
    const done = await admin('POST', '/manual-import', { folder, files })
    if (done.imported !== files.length) throw new Error(`importing ${title}: ${JSON.stringify(done)}`)
  }

  await give('The Lighthouse Keeper')
  await add(movie('dawn'))
  await give('Harbour at Dawn')
  await add(movie('tin'))
  await add(show('house'))
  await give('High Tide House', [[1, 6]])
  await give('Tidewater', [[1, 10], [2, 6], [5, 5]])
  await give('Morning Coast', [[1, 3], [2, 3]])

  // What the admin stopped, and what the admin removed.
  const orchard = await held('The Quiet Orchard')
  await admin('PUT', `/library/${orchard.owner}/${orchard.key}/monitoring`, { monitored: false })
  const meridian = await held('Glass Meridian')
  await admin('DELETE', `/library/${meridian.owner}/${meridian.key}`)

  const mine = () => sam('GET', '/requests/mine')
  await until('the searches to settle and the grab to show', async () => {
    const rows = await mine()
    return rows.some((row) => row.status === 'downloading') && !rows.some((row) => row.status === 'searching')
  })

  return {
    folders,
    defaults,
    held,
    add,
    give,
    mine,
    newznab,
    until,
  }
}

let built = null

/** The household, made once per run and shared by the requester checks. */
export function household(page) {
  built ??= build(page)
  return built
}
