/** Local Jellyfin fixture and real-host cleanup review journey. */
import { createServer } from 'node:http'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'

import { stack } from './journeys.mjs'
import { accessibility, open } from './quality.mjs'

const token = 'synthetic-jellyfin-token'
const guid = (number) => number.toString(16).padStart(32, '0')
const oldDate = new Date(Date.now() - 120 * 86400000).toISOString()
const users = [
  { Id: guid(1), Name: 'Household', Policy: { IsDisabled: false } },
  { Id: guid(2), Name: 'Archived account', Policy: { IsDisabled: true } },
]
const clearHistory = { Played: false, PlayCount: 0, LastPlayedDate: null, PlaybackPositionTicks: 0 }
const remote = (id, type, extra = {}) => ({
  Id: guid(id), Type: type, Name: `Fixture ${id}`, DateCreated: oldDate,
  LocationType: 'FileSystem', ProviderIds: {}, Tags: [], ...extra,
})
const inventory = [
  remote(101, 'Movie', { Name: 'Quiet Movie', ProviderIds: { Tmdb: '8101' } }),
  remote(102, 'Movie', { Name: 'Kept Movie', ProviderIds: { Tmdb: '8102' }, Tags: ['keep'] }),
  remote(103, 'Movie', { Name: 'Viewed Movie', ProviderIds: { Tmdb: '8103' } }),
  remote(104, 'Movie', { Name: 'Unknown Movie', ProviderIds: { Tmdb: '8104' } }),
  remote(201, 'Series', { Name: 'Partly Viewed Series', ProviderIds: { Tvdb: '8201' } }),
  remote(211, 'Season', { SeriesId: guid(201), ParentId: guid(201), IndexNumber: 1 }),
  remote(212, 'Episode', { SeriesId: guid(201), ParentId: guid(211), ParentIndexNumber: 1, IndexNumber: 1 }),
  remote(213, 'Episode', { SeriesId: guid(201), ParentId: guid(211), ParentIndexNumber: 1, IndexNumber: 2 }),
  remote(301, 'Series', { Name: 'Quiet Anime', ProviderIds: { Tvdb: '8301' } }),
  remote(311, 'Season', { SeriesId: guid(301), ParentId: guid(301), IndexNumber: 1 }),
  remote(312, 'Episode', { SeriesId: guid(301), ParentId: guid(311), ParentIndexNumber: 1, IndexNumber: 1 }),
]

async function fixture() {
  const methods = []
  let fail = false
  const server = createServer((request, response) => {
    methods.push(request.method)
    const url = new URL(request.url, 'http://127.0.0.1')
    response.setHeader('Content-Type', 'application/json')
    if (request.method !== 'GET' || !request.headers.authorization?.includes(token)) {
      response.writeHead(401).end(JSON.stringify({ error: 'fixture authorization refused' }))
      return
    }
    if (fail) {
      response.writeHead(503).end(JSON.stringify({ error: 'synthetic media server unavailable' }))
      return
    }
    if (url.pathname === '/Users') response.end(JSON.stringify(users))
    else if (url.pathname === '/System/Info' || url.pathname === '/System/Info/Public') {
      response.end(JSON.stringify({ Id: guid(9), ServerName: 'Synthetic Jellyfin', Version: '12.1.0' }))
    } else if (url.pathname === '/Items') {
      // Account sweeps ask for ids only and send no Fields at all.
      const fields = (url.searchParams.get('Fields') ?? '').split(',').filter((field) => field !== '')
      const types = (url.searchParams.get('IncludeItemTypes') ?? '').split(',').filter((type) => type !== '')
      if (fields.some((field) => !['Tags', 'ProviderIds', 'DateCreated', 'ParentId'].includes(field))) {
        response.writeHead(400).end(JSON.stringify({ error: 'invalid Jellyfin ItemFields enum' }))
        return
      }
      const user = url.searchParams.get('UserId') ?? url.searchParams.get('userId')
      const items = inventory.filter((item) => types.length === 0 || types.includes(item.Type)).map((item) => {
        if (user === null) return item
        if (item.Id === guid(104) && user === guid(2)) return item
        const watched = user === guid(2) && [guid(103), guid(213)].includes(item.Id)
        return { ...item, UserData: watched
          ? { Played: true, PlayCount: 1, LastPlayedDate: oldDate, PlaybackPositionTicks: 0 }
          : clearHistory }
      })
      const offset = Number(url.searchParams.get('StartIndex') ?? 0)
      const limit = Number(url.searchParams.get('Limit') ?? 200)
      response.end(JSON.stringify({ Items: items.slice(offset, offset + limit), TotalRecordCount: items.length, StartIndex: offset }))
    } else response.writeHead(404).end(JSON.stringify({ error: 'unknown fixture route' }))
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  return {
    url: `http://127.0.0.1:${server.address().port}`,
    fail: (value) => { fail = value },
    methods,
    close: () => new Promise((resolve) => server.close(resolve)),
  }
}

async function api(path, method = 'GET', body) {
  const response = await fetch(`${stack.solarr}/api/v1${path}`, {
    method, headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  })
  if (!response.ok) throw new Error(`${method} ${path}: ${response.status} ${await response.text()}`)
  return response.json()
}

async function seed() {
  const library = process.env.WEB_VERIFY_LIBRARY
  if (!library) throw new Error('cleanup needs its disposable library')
  const incoming = `${library}/cleanup-incoming`
  mkdirSync(incoming, { recursive: true })
  const root = (await api('/root-folders', 'POST', { path: library }))
  const movies = [
    ['quiet-movie', 'Quiet Movie', 8101], ['kept-movie', 'Kept Movie', 8102],
    ['viewed-movie', 'Viewed Movie', 8103], ['unknown-movie', 'Unknown Movie', 8104],
  ]
  const files = []
  for (const [key, title, tmdb_id] of movies) {
    await api('/movies', 'POST', { key, title, tmdb_id, year: 2000,
      editions: [{ key: 'default', is_default: true }],
      details: { path: `${library}/${title}`, root_folder: root.path } })
    const path = `${title.replaceAll(' ', '.')}.2000.mkv`
    writeFileSync(`${incoming}/${path}`, `fixture:${key}`)
    files.push({ path, target: `movie/${key}`, item_keys: ['default'] })
  }
  for (const [key, title, tvdb_id, anime] of [
    ['partly-viewed', 'Partly Viewed Series', 8201, false], ['quiet-anime', 'Quiet Anime', 8301, true],
  ]) {
    await api('/series', 'POST', { key, title, tvdb_id,
      ...(anime ? { preferred_shape: 'absolute-episode' } : {}),
      episodes: [{ key: 'e1', season: 1, number: 1, absolute_numbers: [1] }, ...(anime ? [] : [{ key: 'e2', season: 1, number: 2 }])],
      details: { path: `${library}/${title}`, root_folder: root.path } })
    const path = `${title.replaceAll(' ', '.')}.S01E01.mkv`
    writeFileSync(`${incoming}/${path}`, `fixture:${key}`)
    files.push({ path, target: `tv/${key}`, item_keys: ['e1'] })
  }
  const imported = await api('/manual-import', 'POST', { folder: incoming, files })
  if (imported.imported !== files.length) throw new Error(`cleanup fixture import failed: ${JSON.stringify(imported)}`)
  return (await api('/item-files')).map((file) => ({ ...file, bytes: readFileSync(file.path, 'utf8') }))
}

async function keyboardActivate(page, locator) {
  await locator.focus()
  await page.keyboard.press('Enter')
}

async function settled(id) {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    const scan = await api(`/cleanup/scans/${id}`)
    if (!['queued', 'running'].includes(scan.state)) return scan
    await new Promise((resolve) => setTimeout(resolve, 50))
  }
  throw new Error('cleanup scan did not settle')
}

export async function cleanupReview(page, outDirectory) {
  const media = await fixture()
  try {
    const before = await seed()
    await open(page, `${stack.solarr}/settings/media-servers`)
    await keyboardActivate(page, page.getByRole('button', { name: 'Add a media server', exact: true }))
    const dialog = page.getByRole('dialog')
    await dialog.getByRole('textbox', { name: 'Name', exact: true }).fill('Synthetic Jellyfin')
    await dialog.getByRole('textbox', { name: 'Server URL', exact: true }).fill(media.url)
    await dialog.getByLabel('API key', { exact: true }).fill(token)
    const probeResponse = page.waitForResponse((response) =>
      response.url().endsWith('/media-servers/test') && response.request().method() === 'POST')
    await keyboardActivate(page, dialog.getByRole('button', { name: 'Test', exact: true }))
    if (!(await (await probeResponse).json()).ok) throw new Error('Jellyfin connection probe failed')
    const saveResponse = page.waitForResponse((response) =>
      response.url().endsWith('/media-servers') && response.request().method() === 'POST')
    await keyboardActivate(page, dialog.getByRole('button', { name: 'Save', exact: true }))
    const saved = await (await saveResponse).json()
    if (JSON.stringify(saved).includes(token)) throw new Error('media server credentials leaked')
    // Saved is done: the editor closes itself.
    await dialog.waitFor({ state: 'hidden' })

    await open(page, `${stack.solarr}/cleanup`)
    async function scan() {
      const response = page.waitForResponse((value) =>
        value.url().endsWith('/cleanup/scans') && value.request().method() === 'POST')
      await keyboardActivate(page, page.getByRole('button', { name: 'Scan', exact: true }))
      const accepted = await response
      if (accepted.status() !== 202) throw new Error('cleanup scan admission failed')
      return settled((await accepted.json()).id)
    }
    const first = await scan()
    if (first.state !== 'completed' || first.user_count !== 2) throw new Error(`cleanup scan incomplete: ${JSON.stringify(first)}`)
    const rows = (await api(`/cleanup/candidates?scan_id=${first.id}&status=all`)).items
    const expected = { 'quiet-movie': 'candidate', 'kept-movie': 'protected', 'viewed-movie': 'watched', 'unknown-movie': 'unknown', 'partly-viewed': 'watched', 'quiet-anime': 'candidate' }
    for (const [key, status] of Object.entries(expected)) {
      const row = rows.find((value) => value.target.key === key)
      if (row?.status !== status) throw new Error(`incorrect cleanup result for ${key}: ${JSON.stringify(row)}`)
    }
    const anime = await api(`/cleanup/candidates?scan_id=${first.id}&preset=anime&limit=1`)
    if (anime.total !== 1 || anime.items[0]?.target.key !== 'quiet-anime') throw new Error('anime preset did not filter before paging')
    await page.getByRole('link', { name: 'Quiet Movie', exact: true }).waitFor()
    const exclusionResponse = page.waitForResponse((value) =>
      value.url().endsWith('/cleanup/exclusions') && value.request().method() === 'PUT')
    await keyboardActivate(page, page.getByRole('button', { name: 'Exclude Quiet Movie from cleanup review', exact: true }))
    if (!(await exclusionResponse).ok()) throw new Error('cleanup exclusion failed')
    await page.getByRole('link', { name: 'Quiet Movie', exact: true }).waitFor({ state: 'hidden' })
    await page.reload()
    await page.getByRole('link', { name: 'Quiet Anime', exact: true }).waitFor()
    if (await page.getByRole('link', { name: 'Quiet Movie', exact: true }).count()) throw new Error('exclusion was lost on reload')
    const statusFilter = page.getByRole('button', { name: /Review status/ })
    if (!(await statusFilter.isVisible())) {
      await keyboardActivate(page, page.getByRole('button', { name: /^Filters/ }))
    }
    await keyboardActivate(page, statusFilter)
    await keyboardActivate(page, page.getByRole('option', { name: 'Excluded', exact: true }))
    await page.getByRole('button', { name: 'Include again in cleanup review: Quiet Movie', exact: true }).waitFor()
    await page.screenshot({ path: `${outDirectory}/cleanup-review-results.png`, fullPage: true, animations: 'disabled' })

    media.fail(true)
    const failed = await scan()
    if (failed.state !== 'failed') throw new Error('failed media-server scan became successful')
    const failedRows = await api(`/cleanup/candidates?scan_id=${failed.id}`)
    if (failedRows.total !== 0) throw new Error('failed scan exposed eligible candidates')
    await page.reload()
    await page.getByText(failed.message, { exact: true }).first().waitFor()
    media.fail(false)
    const recovered = await scan()
    if (recovered.state !== 'completed') throw new Error('explicit rescan did not recover')
    const newRows = (await api(`/cleanup/candidates?scan_id=${recovered.id}&status=all`)).items
    if (newRows.find((row) => row.target.key === 'quiet-movie')?.status !== 'excluded') throw new Error('exclusion was lost across scans')
    // The page reopens on the status last chosen, which was Excluded.
    await open(page, `${stack.solarr}/cleanup?status=candidate`)
    await page.getByRole('link', { name: 'Quiet Anime', exact: true }).waitFor()
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw new Error('cleanup review overflows viewport')
    await page.screenshot({ path: `${outDirectory}/cleanup-review-completed.png`, fullPage: true, animations: 'disabled' })
    const after = await api('/item-files')
    if (after.length !== before.length) throw new Error('cleanup review changed the managed record count')
    for (const file of before) {
      const { bytes, ...record } = file
      const current = after.find((value) => value.target === file.target && value.item === file.item)
      if (JSON.stringify(current) !== JSON.stringify(record) || readFileSync(file.path, 'utf8') !== bytes) {
        throw new Error('cleanup review changed managed files or records')
      }
    }
    if (!media.methods.length || media.methods.some((method) => method !== 'GET')) throw new Error('connector issued a destructive media-server request')
    return { allAccounts: 2, presets: ['movies', 'series', 'anime'], excludedAfterReloadAndRescan: true,
      failureRecovery: true, unchangedFiles: before.length, readOnlyCalls: media.methods.length,
      keyboard: true, accessibility: await accessibility(page, ['/cleanup']) }
  } finally {
    await media.close()
  }
}
