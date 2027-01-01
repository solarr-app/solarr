/**
 * The Phase 3.5 qualification runner.
 *
 * One process, one browser engine, one mode. The shell script owns what state
 * each run starts from, because a journey that configures a host cannot be run
 * twice against the same host and mean anything the second time.
 *
 *   WEB_VERIFY_BROWSER  chromium | firefox | webkit
 *   WEB_VERIFY_MODE     journeys | failures | quality | tier0 | scale | smoke
 *   WEB_VERIFY_OUT      where the evidence document is written
 *   WEB_VERIFY_VIEWPORT desktop | phone390x844
 */

import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'

import * as journeys from './journeys.mjs'
import { audiobooks } from './audiobooks.mjs'
import { fileOrganization } from './file-organization.mjs'
import { identifiers } from './identifiers.mjs'
import { cleanupReview } from './cleanup-review.mjs'
import {
  requestCalendar,
  requesterForm,
  requesterLibraryLink,
  requests,
  requestsAdmin,
  requestsOff,
  requestTitle,
} from './requester.mjs'
import { UNAVAILABLE_READ } from './requester-fixture.mjs'
import { stack } from './journeys.mjs'
import { transportRecovery } from './transport.mjs'
import {
  boundedTarget,
  consoleClean,
  documentTitles,
  failedReads,
  largeTargetSelection,
  pendingChrome,
  targetHeadings,
} from './tier0.mjs'
import {
  accessibility,
  ariaTrees,
  fatalFindings,
  keyboard,
  narrow,
  open,
  pseudoEdgeStates,
  pseudoLocalization,
  responsiveGeometry,
  scale,
} from './quality.mjs'

// Playwright is the frontend workspace's dependency, and these specs are not
// part of any package, so the package is imported by the path the container
// mounts it at rather than by resolution from this file.
const { chromium, firefox, webkit } = await import(
  process.env.WEB_VERIFY_PLAYWRIGHT ?? '/repo/frontend/node_modules/playwright/index.mjs'
)

const engines = { chromium, firefox, webkit }
const engineName = process.env.WEB_VERIFY_BROWSER ?? 'chromium'
const mode = process.env.WEB_VERIFY_MODE ?? 'journeys'
const viewportName = process.env.WEB_VERIFY_VIEWPORT ?? 'desktop'
const viewports = {
  desktop: { height: 900, width: 1440 },
  phone390x844: { height: 844, width: 390 },
  phone320x568: { height: 568, width: 320 },
}
const viewport = viewports[viewportName]
if (viewport === undefined) throw new Error(`unknown viewport ${viewportName}`)
const out = process.env.WEB_VERIFY_OUT ?? `/work/out/${mode}-${engineName}.json`
const outDirectory = out.slice(0, out.lastIndexOf('/'))

/** Routes every pass covers. The target's own route is appended once it exists. */
const ROUTES = [
  '/',
  '/library',
  '/discover',
  '/calendar',
  '/queue',
  '/history',
  '/settings',
  '/settings/media-management',
  '/settings/profiles',
  '/settings/formats',
  '/settings/indexers',
]

async function native(path) {
  const answer = await fetch(`${stack.solarr}/api/v1${path}`, {
    headers: { 'X-Api-Key': stack.solarrKey },
  })
  if (!answer.ok) throw new Error(`native GET ${path} answered ${answer.status}`)
  return answer.json()
}

/**
 * Every word this host owns, read from the host.
 *
 * The pseudo-locale audit needs to tell "the client never translated this"
 * from "the host said this and the client is quoting it". Anything that came
 * out of the host — a path, a plugin id, a title, a status, a quality name —
 * is the second kind.
 */
async function hostWords() {
  // The account menu names whoever signed in (ADR-0054): a word the host
  // holds, not one a catalog could translate.
  const words = new Set(['Solarr', 'en', 'XA', process.env.SOLARR_USERNAME ?? 'verify-admin'])
  const add = (value) => {
    for (const run of String(value ?? '').match(/[A-Za-z][A-Za-z'’-]{2,}/gu) ?? []) words.add(run)
  }
  const addValues = (value) => {
    if (value !== null && typeof value === 'object') {
      for (const child of Object.values(value)) addValues(child)
    } else add(value)
  }
  const collections = [
    ['/root-folders', ['path', 'name']],
    ['/quality-profiles', ['key', 'name']],
    ['/quality-definitions', ['id', 'name', 'source', 'modifier']],
    ['/custom-formats', ['key', 'name']],
    ['/indexers', ['key', 'name', 'plugin_id', 'status', 'message']],
    ['/download-clients', ['key', 'name', 'plugin_id', 'status', 'message']],
    ['/metadata-providers', ['key', 'name', 'plugin_id', 'status', 'message']],
    ['/notifiers', ['key', 'name', 'plugin_id', 'status', 'message']],
  ]
  for (const [path, fields] of collections) {
    for (const row of await native(path)) for (const field of fields) add(row[field])
  }
  // Naming formats are the host's token syntax ({Movie CleanTitle}), and
  // their examples are paths it renders from its own sample titles: neither
  // is a sentence a catalog could translate.
  for (const scheme of (await native('/naming')).schemes ?? []) {
    for (const field of scheme.fields ?? []) {
      add(field.value)
      add(field.default)
      for (const token of field.tokens ?? []) add(token.name)
      for (const choice of field.choices ?? []) add(choice)
    }
    for (const example of scheme.examples ?? []) add(example.path)
  }
  // The last RSS sync and sweep, summarised in the host's words on the
  // Indexers settings beside their translated labels.
  for (const path of ['/settings/rss-sync', '/settings/search-sweep']) {
    add((await native(path)).last_summary)
  }
  for (const kind of ['indexer', 'download-client', 'metadata-provider', 'notifier']) {
    for (const manifest of await native(`/plugins?kind=${kind}`)) {
      add(manifest.plugin_id)
      for (const field of manifest.configuration ?? []) add(field.name)
    }
  }
  const library = await native('/library?page_size=50')
  for (const row of library.items ?? []) {
    add(row.title)
    add(row.owner)
    add(row.kind)
    // The opaque target and item keys the host mints. A queue or history row
    // shows the key of the thing it is about, and a key is the host's own
    // word by construction — there is no catalog entry for an identifier.
    add(row.target)
    add(row.key)
    const target = await native(`/library/${row.owner}/${row.key}`)
    // An automatic search's outcome message ("search cancelled"), shown on
    // the status panel in the host's words beside its translated label.
    const operations = await native(`/search-operations?target=${encodeURIComponent(row.target)}&limit=20`)
    for (const operation of operations ?? []) add(operation.message)
    add(target.assigned_profile)
    add(target.effective_profile)
    // Provider descriptions/status/credits remain the provider's words.
    addValues(target.metadata)
    // What ffprobe read from each file (ADR-0070): codecs, track languages
    // ("eng") and titles are the file's words, shown beside translated labels.
    const files = await native(`/library/${row.owner}/${row.key}/media`)
    addValues(files)
    // A track's language code is shown as the platform's name for it ("English"),
    // like the month names below.
    for (const { media } of files) {
      for (const { language } of [...(media?.audio ?? []), ...(media?.subtitles ?? [])]) {
        if (language) add(new Intl.DisplayNames(['en'], { type: 'language' }).of(language))
      }
    }
    for (const item of target.items ?? []) {
      add(item.key)
      add(item.label)
      // The episode's own title, shown beside its label.
      add(item.name)
      // Why the host still wants a better file for this item, in its words.
      add(item.wanted_reason)
    }
  }
  for (const row of (await native('/history?page_size=50')).items ?? []) {
    for (const field of ['message', 'state', 'release_title', 'title', 'quality', 'target']) add(row[field])
    for (const item of row.items ?? []) add(item)
  }
  for (const row of (await native('/queue')).items ?? []) {
    add(row.release?.title)
    add(row.state)
    add(row.message)
    add(row.quality)
    add(row.indexer)
    add(row.download_client)
    add(row.target)
    for (const item of row.items ?? []) add(item)
    for (const format of row.matched_formats ?? []) add(format)
    // Why the host refused a release, in the host's own words, shown on the
    // queue row that failed.
    for (const rejection of row.rejections ?? []) {
      add(rejection.title)
      add(rejection.reason)
      add(rejection.indexer)
    }
  }
  // Dates and times are formatted by the platform for the reader's locale
  // rather than translated from a catalog, so a month or weekday name is not
  // an untranslated literal. `en-XA` is an English-based pseudo-locale, so
  // what Intl gives it is the English names.
  for (let month = 0; month < 12; month += 1) {
    for (const style of ['long', 'short']) {
      add(new Intl.DateTimeFormat('en', { month: style }).format(new Date(Date.UTC(2020, month, 1))))
    }
  }
  for (let day = 4; day < 11; day += 1) {
    for (const style of ['long', 'short']) {
      add(new Intl.DateTimeFormat('en', { weekday: style }).format(new Date(Date.UTC(2020, 0, day))))
    }
  }
  // "Today", "Yesterday" and "Tomorrow" are Intl's relative days,
  // the platform's words like the month names.
  for (const days of [-1, 0, 1]) {
    add(new Intl.RelativeTimeFormat('en', { numeric: 'auto' }).format(days, 'day'))
  }
  // The ffprobe the host found, named on Media management (ADR-0070): a path.
  add((await native('/settings/media-analysis')).ffprobe)
  return words
}

/** Every library target's own route: the kinds do not share a layout. */
async function targetRoutes() {
  const library = await native('/library?page_size=50')
  return (library.items ?? []).map((row) => `/library/${row.owner}/${row.key}`)
}

async function runJourneys(page) {
  const evidence = {}
  // The journeys are one chain: a search means nothing without the add before
  // it, so the first failure ends the run with everything up to it recorded.
  const run = async (name, body) => {
    evidence[name] = await step(name, body)
    if (!evidence[name].ok) console.error(`FAILED ${name}: ${evidence[name].error}`)
    return evidence[name].ok
  }
  if (!(await run('signIn', () => journeys.signIn(page)))) return evidence
  if (!(await run('configure', () => journeys.configure(page)))) return evidence
  if (!(await run('add', () => journeys.add(page)))) return evidence
  const target = evidence.add.result.target
  if (!(await run('search', () => journeys.search(page, target)))) return evidence
  if (!(await run('durableSearch', () => journeys.durableSearch(page, target)))) return evidence
  if (!(await run('import', () => journeys.importDownload(page, target)))) return evidence
  if (!(await run('recover', () => journeys.recover(page, target)))) return evidence

  // The series half of the same loop, on the same host. It runs after the
  // movie's recovery because recovery is the one step that reaches past the
  // browser — it takes files off the disk — and it should take only the
  // movie's.
  if (!(await run('addSeries', () => journeys.add(page, 'Show Name', '/library/shows', 'series')))) {
    return evidence
  }
  const series = evidence.addSeries.result.target
  // S01E02 by name: the fixture builds its decoy by moving that episode's
  // number, so a different episode would answer with two identical releases.
  if (!(await run('searchSeries', () => journeys.search(page, series, /^Choose S01E02/)))) {
    return evidence
  }
  if (!(await run('grabSeries', () => journeys.grab(page)))) return evidence
  await run('importSeries', () => journeys.importDownload(page, series))
  return evidence
}

async function runQuality(page) {
  await journeys.signIn(page)
  const routes = [...ROUTES, ...(await targetRoutes())]
  const evidence = {}
  evidence.accessibility = await step('accessibility', () => accessibility(page, routes))
  evidence.keyboard = await step('keyboard', () => keyboard(page))
  evidence.ariaTrees = await step('ariaTrees', () => ariaTrees(page, ['/library', '/settings']))
  evidence.narrow = await step('narrow', () => narrow(page, routes))
  evidence.responsiveGeometry = await step('responsiveGeometry', () => responsiveGeometry(page))
  const words = await hostWords()
  evidence.pseudoEdgeStates = await step('pseudoEdgeStates', () => pseudoEdgeStates(page, words))
  evidence.pseudoLocalization = await step('pseudoLocalization', async () => {
    const results = []
    const original = page.viewportSize()
    const errors = []
    const onError = (error) => errors.push(String(error))
    const onConsole = (message) => {
      if (/hydrat|minified react error #(418|423|425)/iu.test(message.text())) errors.push(message.text())
    }
    page.on('pageerror', onError)
    page.on('console', onConsole)
    try {
      for (const [name, size] of Object.entries(viewports)) {
        await page.setViewportSize(size)
        results.push(...(await pseudoLocalization(page, routes, words)).map((result) => ({ ...result, viewport: name })))
      }
      if (errors.length > 0) throw new Error(`pseudo-locale browser errors: ${JSON.stringify(errors)}`)
      return results
    } finally {
      page.off('pageerror', onError)
      page.off('console', onConsole)
      if (original !== null) await page.setViewportSize(original)
    }
  })
  return evidence
}

async function runFailures(page) {
  const { failureJourneys } = await import('./failures.mjs')
  const evidence = {}
  for (const [name, run] of Object.entries({ transportRecovery, ...failureJourneys })) {
    evidence[name] = await step(name, () => run(page))
    if (!evidence[name].ok) break
  }
  return evidence
}

/**
 * The audit's Tier 0, asserted rather than described.
 *
 * Runs on the host the journeys configured, because every one of these is a
 * statement about a populated page: a target with no items has no rows to
 * bound and no title to be headed by.
 */
/**
 * What a target page may cost, whatever its size.
 *
 * The audit measured 4743px on a four-series library. Half of that is the
 * ceiling: a target past 3000px has stopped being bounded even if it is no
 * longer the worst page in the application. The row figure is a budget rather
 * than a ceiling — a target with fewer items than it is held to its own count.
 */
const CEILING = { height: 3000, rows: 60 }

async function runTier0(page) {
  await journeys.signIn(page)
  const library = await native('/library?page_size=50')
  const targets = (library.items ?? []).map((row) => ({
    items: row.item_count ?? 0,
    route: `/library/${row.owner}/${row.key}`,
    title: row.title,
  }))
  // Every step below is about a populated page. An empty library would pass
  // them all by having nothing to be wrong about, which is the one result this
  // lane must never report.
  if (targets.length === 0) throw new Error('tier0 needs a populated library; this host has none')
  const routes = [...ROUTES, ...targets.map((target) => target.route), '/wanted']
  const evidence = {}
  evidence.consoleClean = await step('consoleClean', () =>
    consoleClean(page, routes, stack.solarr),
  )
  evidence.documentTitles = await step('documentTitles', () =>
    documentTitles(page, routes, stack.solarr),
  )
  evidence.targetHeadings = await step('targetHeadings', () =>
    targetHeadings(page, targets, stack.solarr),
  )
  evidence.pendingChrome = await step('pendingChrome', () =>
    pendingChrome(page, ['/library', '/wanted', '/queue', ...targets.map((t) => t.route)], stack.solarr),
  )
  evidence.failedReads = await step('failedReads', () =>
    failedReads(page, targets[0].route, stack.solarr),
  )
  for (const target of targets) {
    evidence[`bounded:${target.route}`] = await step(`bounded:${target.route}`, () =>
      boundedTarget(page, target.route, stack.solarr, target.items, CEILING),
    )
  }
  if (targets.some((target) => target.route === '/library/tv/bounded-series')) {
    evidence.largeTargetSelection = await step('largeTargetSelection', () =>
      largeTargetSelection(page, stack.solarr, viewports, CEILING),
    )
  } else if (process.env.WEB_VERIFY_REQUIRE_LARGE_TARGET === '1') {
    evidence.largeTargetSelection = await step('largeTargetSelection', () => {
      throw new Error('required 160-episode Bounded Series fixture is missing')
    })
  }
  // No silent coverage: on this host every target is small, and a ceiling
  // nothing crossed is a ceiling nothing defends. Say so rather than let the
  // passing steps imply otherwise.
  const exercised = targets.filter((target) => target.items > CEILING.rows)
  if (exercised.length === 0) {
    console.log(
      `tier0: no target exceeds ${CEILING.rows} items, so the row budget was not ` +
        `exercised. The ${CEILING.height}px ceiling and the closed-section check ran on ` +
        'every target regardless of size.',
    )
  }
  return evidence
}

async function runScale(page) {
  await journeys.signIn(page)
  const library = await native('/library?kind=movie&page_size=1')
  return { scale: await step('scale', () => scale(page, library.total ?? 0, 'movie')) }
}

/** Focused checks on a synthetic host owned by tools/ui_verify.py. */
/** Geometry and keyboard behavior for Library filters and Wanted actions. */
async function selectionLayout(page) {
  // Many tags must not grow the filters: they stay behind one button.
  const tags = Array.from({ length: 30 }, (_, index) => ({ id: 9000 + index, label: `layout-tag-${index + 1}` }))
  const tagsRead = (url) => url.pathname === '/api/v1/tags'
  await page.route(tagsRead, (route) => route.fulfill({ json: tags }))
  await open(page, `${stack.solarr}/library`)
  const filters = page.getByTestId('library-filter-fields')
  await filters.waitFor()
  if (viewportName !== 'desktop') {
    // A phone reaches titles before filters. The first title must be
    // on screen with the facets folded, then the Filters control opens them.
    // Posters are the default Library layout.
    const firstTitle = page.getByTestId('library-targets-posters').getByRole('link').first()
    await firstTitle.waitFor()
    // A fresh host leads with its setup checklist; the promise is that
    // the library section itself shows a title before its filters, so measure
    // from that section's top edge rather than the page's. Posters are the
    // default, so a title is its card: a clear slice of the first card
    // must be on screen, not the caption under its artwork.
    const section = await page.getByRole('region', { name: 'Combined library' }).boundingBox()
    const card = await page.getByTestId('library-targets-posters').locator('li').first().boundingBox()
    const header = await page.locator('header').boundingBox()
    const viewportHeight = await page.evaluate(() => innerHeight)
    const visible = !section || !card || !header ? 0 : viewportHeight - header.height - (card.y - section.y)
    if (visible < 96) throw new Error(`phone Library does not show a title before scrolling: ${visible}px of the first card`)
    const toggle = page.getByRole('button', { name: /^Filters/ })
    if (await toggle.getAttribute('aria-expanded') !== 'false') throw new Error('phone Library filters are not folded by default')
    await toggle.click()
    if (await toggle.getAttribute('aria-expanded') !== 'true') throw new Error('Filters control did not open')
  }
  const search = await measureSearchAction(page)
  const mediaTabs = page.getByRole('tablist', { name: 'Media type' })
  await mediaTabs.waitFor()
  if (await mediaTabs.evaluate((node) => node.scrollWidth > node.clientWidth + 1)) {
    throw new Error('library Media type tablist overflows horizontally')
  }
  const controls = await filters.locator('input[type="search"], button[aria-haspopup="listbox"]').evaluateAll((nodes) =>
    nodes.map((node) => node.getBoundingClientRect().toJSON()),
  )
  if (controls.length !== 3) throw new Error(`expected three library fields, got ${controls.length}`)
  for (let i = 1; i < controls.length; i += 1) {
    const previous = controls[i - 1]
    const current = controls[i]
    if (viewportName === 'desktop' ? Math.abs(current.top - previous.top) > 1 : current.top < previous.bottom) {
      throw new Error(`library fields are misaligned: ${JSON.stringify(controls)}`)
    }
  }
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw new Error('library filters overflow')
  await page.screenshot({ path: `${outDirectory}/library-filters.png`, animations: 'disabled' })
  const tagButton = page.getByRole('button', { name: 'Tags', exact: true })
  await tagButton.waitFor()
  const bar = await page.getByRole('group', { name: 'Filters' }).boundingBox()
  // Two rows of controls; the chips once took four with this many tags.
  if (viewportName === 'desktop' && (!bar || bar.height > 140)) throw new Error(`library filters grew to ${bar?.height}px`)
  await tagButton.click()
  const tagPanel = page.getByTestId('library-tags')
  await tagPanel.getByRole('searchbox', { name: 'Find a tag' }).waitFor()
  const panel = await tagPanel.boundingBox()
  if (!panel || panel.x < 0 || panel.y < 0 || panel.x + panel.width > viewport.width || panel.y + panel.height > viewport.height) {
    throw new Error(`the tag list leaves the viewport: ${JSON.stringify(panel)}`)
  }
  const clear = await tagPanel.getByRole('button', { name: 'Clear tag filter' }).boundingBox()
  if (!clear || clear.y + clear.height > panel.y + panel.height) throw new Error('a long tag list hides its Clear button')
  await page.screenshot({ path: `${outDirectory}/library-tag-filter.png`, animations: 'disabled' })
  await page.keyboard.press('Escape')
  await tagPanel.waitFor({ state: 'hidden' })
  await page.unroute(tagsRead)

  // With a title selected, a click on another poster toggles it rather
  // than opening it; clearing the selection gives the art its link back.
  const posters = page.getByTestId('library-targets-posters').locator('li')
  if (await posters.count() < 2) throw new Error('poster selection needs two library titles')
  const firstPosterBox = posters.nth(0).getByRole('checkbox')
  const secondBox = posters.nth(1).getByRole('checkbox')
  await firstPosterBox.focus()
  await page.keyboard.press('Space')
  const libraryToolbar = page.getByRole('region', { name: 'Edit the selected titles' })
  await settleSelection(libraryToolbar)
  const boxCursor = await posters.nth(1).locator('label').evaluate((node) => getComputedStyle(node).cursor)
  if (boxCursor !== 'pointer') throw new Error(`a selecting card's box shows the ${boxCursor} cursor`)
  await posters.nth(1).locator('[data-poster]').click()
  if (!new URL(page.url()).pathname.endsWith('/library')) throw new Error(`poster click navigated while selecting: ${page.url()}`)
  if (!await secondBox.isChecked()) throw new Error('poster click did not toggle the selection')
  await page.screenshot({ path: `${outDirectory}/library-poster-selection.png`, animations: 'disabled' })
  await libraryToolbar.getByRole('button', { name: 'Clear the selection' }).click()
  await settleSelection(libraryToolbar, { active: false })
  await posters.nth(1).locator('[data-poster]').click()
  await page.waitForURL(/\/library\/[^/]+\/[^/]+/)

  const rows = Array.from({ length: 40 }, (_, index) => ({
    cutoff_unmet: 0, key: `bounded-${index + 1}`, kind: 'series', missing: 3, only: null, owner: 'tv',
    profile: 'web', profile_name: 'HD-1080p', target: `tv/bounded-${index + 1}`, title: `Bounded Series ${index + 1}`,
  }))
  await page.route('**/api/v1/wanted-titles**', (route) => route.fulfill({
    json: { items: rows, page: 1, page_size: 50, pages: 1, total: rows.length },
  }))
  await open(page, `${stack.solarr}/wanted`)
  const toolbar = page.getByRole('region', { name: 'Act on the selected titles' })
  const first = page.getByRole('checkbox', { name: 'Select Bounded Series 1', exact: true })
  const middle = page.getByRole('checkbox', { name: 'Select Bounded Series 20', exact: true })
  await first.waitFor()
  await toolbar.waitFor({ state: 'attached' })
  const inactive = await toolbar.boundingBox()
  if (!inactive || inactive.height > 1 || await toolbar.getByRole('button').count()) throw new Error('Wanted has a bulky empty toolbar')
  await first.focus()
  await page.keyboard.press('Space')
  await settleSelection(toolbar)
  if (!await first.evaluate((node) => node === document.activeElement)) throw new Error('Wanted selection lost keyboard focus')
  const before = await toolbar.boundingBox()
  const firstBox = await first.boundingBox()
  if (!before || !firstBox || before.y + before.height > firstBox.y) throw new Error('Wanted actions are not above the rows')
  await middle.evaluate((node) => node.scrollIntoView({ block: 'center' }))
  await middle.focus()
  await page.keyboard.press('Space')
  await selectionReach(page, 'Wanted', toolbar, await middle.evaluate((node) => node.closest('tr, li')?.getBoundingClientRect().toJSON()))
  // Below `sm` the actions stay above the list; go back up to use them.
  await toolbar.scrollIntoViewIfNeeded()
  const trigger = toolbar.getByRole('button', { name: 'Search selected' })
  await trigger.focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'Act on the selected titles' })
  await dialog.getByRole('button', { name: 'Search 2 titles' }).waitFor()
  await dialog.getByText(/searched season by season/).waitFor()
  const reviewed = await dialog.getByRole('listitem').allTextContents()
  if (JSON.stringify(reviewed) !== JSON.stringify(['Bounded Series 1 — 3', 'Bounded Series 20 — 3'])) throw new Error(`Wanted review expanded its selected scope: ${JSON.stringify(reviewed)}`)
  await page.screenshot({ path: `${outDirectory}/wanted-search-review.png`, animations: 'disabled' })
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'hidden' })
  if (!await trigger.evaluate((node) => node === document.activeElement)) throw new Error('Wanted dialog did not restore focus')
  await page.screenshot({ path: `${outDirectory}/wanted-selection.png`, animations: 'disabled' })
  await toolbar.getByRole('button', { name: 'Clear the selection' }).focus()
  await page.keyboard.press('Enter')
  if (!await toolbar.evaluate((node) => node === document.activeElement)) throw new Error('clearing selection lost keyboard focus')
  await settleSelection(toolbar, { active: false })
  const cleared = await toolbar.boundingBox()
  if (!cleared || cleared.height > 1 || await toolbar.getByRole('button').count()) throw new Error('Wanted did not return to an empty toolbar')
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw new Error('Wanted actions overflow')
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await first.focus()
  await page.keyboard.press('Space')
  if (await toolbar.evaluate((node) => node.getAnimations({ subtree: true }).length)) throw new Error('selection animation ignores reduced motion')
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.unroute('**/api/v1/wanted-titles**')
  return { controls, search, longList: rows.length, compactEmpty: true, sticky: true, keyboard: true, reducedMotion: true }
}

/** The wide layout's page column; it scrolls in place of the window. */
const PAGE_SCROLLER = '[data-scroll-restoration-id="page"]'

async function sidebarPinned(page) {
  if (viewportName !== 'desktop') throw new Error('sidebar-pinned needs the desktop viewport')
  await open(page, `${stack.solarr}/library`)
  const sidebar = page.getByRole('complementary', { name: 'Sections' })
  const scroller = page.locator(PAGE_SCROLLER)
  await sidebar.waitFor()
  // The synthetic library may be short; a tall page is what is under test.
  await page.locator('#main-content').evaluate((main) => {
    const spacer = document.createElement('div')
    spacer.style.height = '4000px'
    main.append(spacer)
  })
  // Wheel over the page, as a reader would; only the page column may move.
  const box = await page.locator('#main-content').boundingBox()
  if (!box) throw new Error('page content is not rendered')
  await page.mouse.move(box.x + box.width / 2, box.y + 100)
  await page.mouse.wheel(0, 3000)
  await page.waitForFunction((selector) => document.querySelector(selector).scrollTop > 1000, PAGE_SCROLLER)
  const geometry = await page.evaluate(() => ({ scrollY, viewport: innerHeight }))
  if (geometry.scrollY !== 0) throw new Error(`the document scrolled instead of the page column: ${geometry.scrollY}`)
  const side = await sidebar.boundingBox()
  const header = await page.locator('header').boundingBox()
  const lastLink = await sidebar.getByRole('navigation').getByRole('link').last().boundingBox()
  if (!side || !header || !lastLink) throw new Error('shell is not rendered')
  if (Math.abs(side.y) > 1) throw new Error(`sidebar scrolled with the page: ${JSON.stringify(side)}`)
  if (Math.abs(header.y) > 1) throw new Error(`page header scrolled away: ${JSON.stringify(header)}`)
  // Navigation only: the sidebar runs to the viewport foot.
  if (Math.abs(side.y + side.height - geometry.viewport) > 1) {
    throw new Error(`sidebar does not reach the viewport foot: ${JSON.stringify(side)}`)
  }
  if (lastLink.y < 0 || lastLink.y + lastLink.height > side.y + side.height) throw new Error('navigation is not reachable while scrolled')
  await page.screenshot({ path: `${outDirectory}/sidebar-pinned.png` })

  // A new page starts at the top; going back returns to where the reader was.
  const scrolled = await scroller.evaluate((node) => node.scrollTop)
  await sidebar.getByRole('link', { name: 'Wanted', exact: true }).click()
  await page.waitForURL(/\/wanted/)
  if (await scroller.evaluate((node) => node.scrollTop) !== 0) throw new Error('a new page kept the previous scroll position')
  await page.goBack()
  await page.waitForURL(/\/library/)
  await page.waitForFunction(
    ([selector, expected]) => Math.abs(document.querySelector(selector).scrollTop - expected) <= 1,
    [PAGE_SCROLLER, scrolled],
  ).catch(() => { throw new Error('back navigation did not restore the page scroll position') })
  return { pageScroll: scrolled, sidebar: side }
}

/**
 * The top bar holds global things and each page names itself in the
 * content, at 1440, 1024 (the first wide width), 390 and 320 px.
 *
 * Per width and route: exactly one h1, inside `main`, none in the banner; no
 * sideways document scroll.
 * Wide: a title page's banner leads back to the library, the banner's search answers `/` with the sidebar folded and unfolded,
 * and Tab runs skip link, then brand. Phone: the bar is the menu icon, logo, then a
 * search icon that opens the field with the cursor in it.
 */
async function shellLayout(page, routes) {
  const original = page.viewportSize() ?? viewport
  const results = []
  try {
    for (const width of [1440, 1024, 390, 320]) {
      await page.setViewportSize({ height: width > 1000 ? 900 : 844, width })
      for (const route of routes) {
        await open(page, `${stack.solarr}${route}`)
        const banner = page.getByRole('banner')
        const seen = await page.evaluate(() => ({
          bannerHeadings: document.querySelectorAll('header h1').length,
          headings: [...document.querySelectorAll('h1')].map((node) => ({
            inMain: node.closest('main') !== null,
            text: node.textContent?.trim() ?? '',
          })),
          overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        }))
        const evidence = JSON.stringify({ route, width, ...seen })
        if (seen.headings.length !== 1 || !seen.headings[0].inMain || seen.bannerHeadings !== 0) {
          throw new Error(`page heading is not one h1 in the content: ${evidence}`)
        }
        if (seen.overflow > 0) throw new Error(`document scrolls sideways: ${evidence}`)
        if (route.startsWith('/library/') && width >= 1024) {
          await banner.getByRole('link', { name: 'Back to the library' }).waitFor({ timeout: 5_000 })
        }
        const slug = route.replaceAll('/', '_') || '_'
        const screenshot = `${outDirectory}/shell-${width}${slug}.png`
        await page.screenshot({ animations: 'disabled', path: screenshot })
        results.push({ heading: seen.headings[0].text, route, screenshot, width })
      }

      await open(page, `${stack.solarr}${routes[0]}`)
      const banner = page.getByRole('banner')
      if (width >= 1024) {
        // Freshly opened: nothing has focus, so Tab starts at the document's top.
        await page.keyboard.press('Tab')
        if (!(await page.getByRole('link', { name: 'Skip to content' }).evaluate((node) => node === document.activeElement))) {
          throw new Error(`${width}: the skip link is not the first tab stop`)
        }
        await page.keyboard.press('Tab')
        if ((await page.evaluate(() => document.activeElement?.textContent)) !== 'Solarr') {
          throw new Error(`${width}: the brand is not the second tab stop`)
        }
        const search = page.getByRole('combobox', { name: 'Search' })
        for (const fold of ['Collapse sidebar', 'Expand sidebar']) {
          // Focus on the page itself, not a field, as a reader would be.
          await page.locator('#main-content').focus()
          await page.keyboard.press('/')
          await search.waitFor()
          if (!(await search.evaluate((node) => node === document.activeElement))) {
            throw new Error(`${width}: / did not open the command palette before "${fold}"`)
          }
          await page.keyboard.press('Escape')
          await page.getByRole('button', { name: fold }).click()
        }
      } else {
        const menu = await banner.getByRole('button', { name: 'Sections' }).boundingBox()
        const logo = await banner.getByRole('link', { name: 'Solarr home' }).boundingBox()
        const toggle = banner.getByRole('button', { name: 'Search' })
        const icon = await toggle.boundingBox()
        if (!menu || !logo || !icon || !(menu.x < logo.x && logo.x < icon.x)) {
          throw new Error(`${width}: phone bar is not menu, logo, search: ${JSON.stringify({ icon, logo, menu })}`)
        }
        await toggle.click()
        const search = page.getByRole('combobox', { name: 'Search' })
        await search.waitFor()
        if (!(await search.evaluate((node) => node === document.activeElement))) {
          throw new Error(`${width}: the phone search did not open focused`)
        }
        await page.screenshot({ animations: 'disabled', path: `${outDirectory}/shell-${width}-search-open.png` })
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        )
        if (overflow > 0) throw new Error(`${width}: the open phone search scrolls sideways by ${overflow}px`)
        await page.keyboard.press('Escape')
      }
    }
    // Between `sm` and the wide layout the selection toolbar sticks below the
    // banner rather than overlapping it.
    await page.setViewportSize({ height: 1024, width: 768 })
    await open(page, `${stack.solarr}/library?view=list`)
    const banner = page.getByRole('banner')
    // By keyboard, as the selection journeys do: the bar sticks over the list.
    await page.getByRole('checkbox', { name: 'Select every title shown' }).focus({ timeout: 10_000 })
    await page.keyboard.press('Space')
    const toolbar = page.getByTestId('selection-toolbar')
    await toolbar.getByRole('button').first().waitFor({ timeout: 10_000 })
    await page.mouse.wheel(0, 1500)
    await page.waitForFunction(() => scrollY > 300)
    await page.waitForTimeout(300)
    const bar = await toolbar.boundingBox()
    const top = await banner.boundingBox()
    const evidence = JSON.stringify({ bar, header: top })
    if (!bar || !top || bar.y < top.y + top.height - 1) {
      throw new Error(`768: the selection toolbar covers the banner: ${evidence}`)
    }
    const stickyScreenshot = `${outDirectory}/shell-768-search-open-selection.png`
    await page.screenshot({ animations: 'disabled', path: stickyScreenshot })
    results.push({ route: '/library?view=list', screenshot: stickyScreenshot, sticky: { bar, header: top }, width: 768 })
    return { results }
  } finally {
    await page.setViewportSize(original)
  }
}

/** Tailwind's `sm`: where selection actions start following the list down. */
const STICKY_SELECTION_MIN_WIDTH = 640

/**
 * Selection actions stick below the header from `sm` up; on narrower phones
 * they stay above the list, where their wrapped height cannot cover the row
 * being chosen. Either way the bar never covers the header or `row`.
 */
async function selectionReach(page, name, toolbar, row) {
  const bar = await toolbar.boundingBox()
  const header = await page.locator('header').boundingBox()
  const position = await toolbar.evaluate((node) => getComputedStyle(node).position)
  if (!bar || !header || !row) throw new Error(`${name}: selection geometry was unavailable`)
  const evidence = JSON.stringify({ bar, header, row, position })
  if (viewport.width >= STICKY_SELECTION_MIN_WIDTH) {
    if (position !== 'sticky' || bar.y < header.y + header.height - 1 ||
        bar.y + bar.height > viewport.height + 1 || row.y < bar.y + bar.height - 1) {
      throw new Error(`${name}: sticky actions overlap the header or selected row: ${evidence}`)
    }
  } else if (position === 'sticky' || (row.y < bar.y + bar.height - 1 && row.y + row.height > bar.y + 1)) {
    throw new Error(`${name}: phone actions follow the list or cover the selected row: ${evidence}`)
  }
  return { bar, header, row }
}

/**
 * Emptying a selection from far down a list leaves the reader there: `row`
 * stays where it was on screen, give or take the room the actions gave back,
 * though the list may reload. Only where the actions follow the reader; on a phone they are used
 * from the top of the list.
 */
async function keepsPlace(page, name, toolbar, row, empty) {
  if (viewport.width < STICKY_SELECTION_MIN_WIDTH) {
    await empty()
    return null
  }
  await row.evaluate((node) => node.scrollIntoView({ block: 'center' }))
  await settleSelection(toolbar)
  const scrolled = await page.locator(PAGE_SCROLLER).evaluate((node) => node.scrollTop)
  if (scrolled < 200) throw new Error(`${name}: the list is too short to lose a place in: ${scrolled}px`)
  const before = await row.boundingBox()
  const bar = await toolbar.boundingBox()
  await empty()
  await settleSelection(toolbar, { active: false })
  const after = await row.boundingBox()
  // The toolbar and the gap under it leave the page's flow.
  if (!before || !after || !bar || Math.abs(after.y - before.y) > bar.height + 32) {
    throw new Error(`${name}: the list moved under the reader: ${JSON.stringify({ scrolled, before, after })}`)
  }
  return { scrolled, moved: after.y - before.y }
}

/** A press where the control already is: `click()` may scroll the page to it first. */
async function pressInPlace(page, control) {
  // Phone actions stay above the list, so there the reader goes back up to them, clear
  // of a message at the foot of the screen.
  if (viewport.width < STICKY_SELECTION_MIN_WIDTH) {
    await control.evaluate((node) => node.scrollIntoView({ block: 'center' }))
  }
  // A dialog on its way out still covers the page.
  await control.evaluate(async (node) => {
    const reachable = () => {
      const box = node.getBoundingClientRect()
      return node.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2))
    }
    while (!reachable()) await new Promise(requestAnimationFrame)
  })
  const box = await control.boundingBox()
  if (!box) throw new Error('the control to press is not rendered')
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2)
}

/** Wait until the selection actions are open (or put away) and hold still, to be measured or pressed. */
async function settleSelection(toolbar, { active = true } = {}) {
  await toolbar.locator(`> [aria-hidden="${!active}"]`).waitFor({ state: 'attached' })
  await toolbar.evaluate(async (node) => {
    await Promise.all(node.getAnimations({ subtree: true }).map((animation) => animation.finished))
  })
}

async function formAlignment(page) {
  const rows = [
    {
      route: '/settings/formats',
      row: '[data-testid="format-tester"] > div:first-child',
      count: 3,
    },
  ]
  const results = []
  // Discover keeps its search input and submit button aligned without overlap.
  await page.route('**/api/v1/requests/remaining', (route) => (
    route.request().method() === 'GET'
      ? route.fulfill({
          json: [{ can_request: true, cover_aspect: 'poster', kind: 'movie', left: null, set_up: true, weekly_limit: null }],
        })
      : route.fallback()
  ))
  await page.route('**/api/v1/requests/discover**', (route) => (
    route.request().method() === 'GET'
      ? route.fulfill({ json: { items: [], page: 1, total_pages: 1, unavailable_kinds: [], unsupported_kinds: [] } })
      : route.fallback()
  ))
  await open(page, `${stack.solarr}/discover?kind=movie`)
  if (viewportName === 'desktop') {
    results.push(await measureSearchAction(page))
  } else {
    await page.getByRole('searchbox', { name: 'Search', exact: true }).waitFor()
    results.push({ name: 'discover search', ok: true })
  }
  await page.unroute('**/api/v1/requests/remaining')
  await page.unroute('**/api/v1/requests/discover**')
  for (const { route, row, count } of rows) {
    await open(page, `${stack.solarr}${route}`)
    await page.locator(row).waitFor()
    results.push(await measureAlignedRow(page, route, row, count))
  }
  await open(page, `${stack.solarr}/library`)
  results.push(await measureSearchAction(page))
  // The format and provider editors' first rows hold one field each, so there
  // is nothing in them to align.
  return results
}

/**
 * Rows and filters at their real size: what class names cannot prove (jsdom has
 * no layout). A row's action and monitoring state take their own column from
 * 640px up and wrap under the text below it, and a filter fills a phone's width.
 */
async function rowGeometry(page) {
  const phone = viewportName !== 'desktop'
  const box = async (locator) => {
    await locator.waitFor()
    const found = await locator.boundingBox()
    if (found === null) throw new Error('a measured element has no box')
    return found
  }
  const overlaps = (a, b) => a.y < b.y + b.height && b.y < a.y + a.height
  const noOverflow = async (where) => {
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) {
      throw new Error(`${where} overflows sideways`)
    }
  }
  const results = {}
  const sideBySide = (beside, text) => overlaps(beside, text) && beside.x >= text.x + text.width

  // A control that sizes to the page on a phone and to itself on a desktop.
  const fieldFits = (label, control, parent) => {
    if (phone ? control.width < parent.width * 0.9 : control.width > parent.width * 0.6) {
      throw new Error(`${label} is ${control.width}px of ${parent.width}px`)
    }
  }

  // The synthetic host has no metadata provider or destinations; Discover's
  // search card, QuickInspect, and compact Add modal only need their shapes.
  const candidate = {
    abridged: null, authors: [], cover_aspect: 'poster', has_backdrop: false, has_poster: false,
    holding: null, kind: 'movie', namespace: 'tmdb', narrators: [], original_title: '',
    overview: 'A blade runner hunts replicants.', rating: 8.1, request_status: null,
    title: 'Blade Runner', value: '78', year: 1982,
  }
  const titleDetail = {
    abridged: null, authors: [], certification: null, collection_position: null,
    collection_title: null, cover_aspect: 'poster', digital_release: null, genres: ['Sci-Fi'],
    has_backdrop: false, has_poster: false, holding: null, kind: 'movie', namespace: 'tmdb',
    narrators: [], network: null, overview: 'A blade runner hunts replicants.', parts: null,
    physical_release: null, publisher: null, rating: 8.1, rating_votes: 100, requestable: true,
    requests: [], runtime_minutes: 117, status: 'Released', studio: 'Warner Bros.',
    theatrical_release: null, title: 'Blade Runner', trailer_id: null, value: '78', year: 1982,
  }
  const stubs = {
    '**/api/v1/requests/remaining': [{ can_request: true, cover_aspect: 'poster', kind: 'movie', left: null, set_up: true, weekly_limit: null }],
    '**/api/v1/requests/search**': [candidate],
    '**/api/v1/requests/titles/movie/tmdb/78': titleDetail,
    '**/api/v1/requests/defaults': [{
      kind: 'movie', new_requester: { allowed: true, weekly_limit: 5 },
      profile_key: 'web', root_folder_key: '/library', set_up: true, variants: [],
    }],
    '**/api/v1/library/resolve**': {
      addable: true, native: { namespace: 'tmdb', value: '78' }, refused_parts: [],
      target: null, unavailable_reason: null,
    },
    '**/api/v1/library/resolve/batch': { matches: [] },
    '**/api/v1/root-folders': [{ id: 1, name: 'Library', path: '/library' }],
    '**/api/v1/quality-profiles': [{ cutoff: null, cutoff_format_score: 0, domain: 'video', format_scores: {}, groups: [['webdl-1080p']], id: 1, key: 'web', language: null, min_format_score: 0, min_upgrade_format_score: 1, name: 'Web', upgrade_allowed: true }],
  }
  for (const [pattern, json] of Object.entries(stubs)) {
    await page.route(pattern, (route) => (
      route.request().method() === 'GET' || pattern.endsWith('/batch')
        ? route.fulfill({ json })
        : route.fallback()
    ))
  }
  await open(page, `${stack.solarr}/discover?kind=movie&query=blade`)
  const row = page.getByTestId('request-search-results').locator('> *').first()
  const name = await box(row.getByText('Blade Runner', { exact: false }).first())
  const cardPoster = await box(row.locator('[data-poster]').first())
  if (Math.abs(cardPoster.width / cardPoster.height - 2 / 3) > 0.05) {
    throw new Error(`Discover card poster is ${cardPoster.width}x${cardPoster.height}`)
  }
  if (name.y < cardPoster.y + cardPoster.height - 1) {
    throw new Error(`Discover card title is not below its poster: ${JSON.stringify({ cardPoster, name })}`)
  }
  results.discoverCard = { cardPoster, name }
  await row.getByRole('button').first().click()
  const inspect = page.getByRole('dialog')
  await inspect.getByRole('button', { name: 'Add movie', exact: true }).click()
  const submit = page.getByRole('dialog').last().getByRole('button', { name: 'Add movie', exact: true })
  await submit.waitFor()
  // The dialog slides in; its place is where it stops.
  await page.waitForFunction(() => document.getAnimations().every((one) => one.playState !== 'running'))
  const form = await box(submit.locator('xpath=ancestor::form[1]'))
  for (const [label, control] of [
    ['Root folder', page.getByRole('button', { name: /Root folder/ })],
    ['Quality profile', page.getByRole('button', { name: /Quality profile/ })],
    ['Minimum availability', page.getByRole('button', { name: /Minimum availability/ })],
    ['Add movie', submit],
  ]) {
    const measured = await box(control)
    if (label === 'Root folder' || label === 'Quality profile') {
      if (phone ? measured.width < form.width * 0.9 : measured.width > form.width * 0.6) {
        throw new Error(`Add modal ${label} is ${measured.width}px of ${form.width}px`)
      }
    }
    results[`discover:${label}`] = measured
  }
  const height = page.viewportSize().height
  if (form.y < 0 || form.y + form.height > height + 1) throw new Error(`Add modal is out of view: ${JSON.stringify({ form, height })}`)
  await noOverflow('/discover')
  for (const pattern of Object.keys(stubs)) await page.unroute(pattern)

  // The list layout: a title's monitoring state beside it, or under it on a phone.
  await open(page, `${stack.solarr}/library?view=list`)
  const list = page.getByTestId('library-targets')
  const first = list.locator('> *').first()
  const listBox = await box(list)
  const title = await box(first.getByRole('link').last())
  const monitoring = await box(first.getByText('Monitored').first())
  if (phone ? monitoring.y < title.y + title.height : !sideBySide(monitoring, title)) {
    throw new Error(`Library row monitoring is misplaced: ${JSON.stringify({ monitoring, title })}`)
  }
  results.libraryRow = { monitoring, title }
  // Its cover keeps a poster's shape, drawn or not.
  const poster = await box(first.locator('[data-poster]').first())
  if (Math.abs(poster.width / poster.height - 2 / 3) > 0.05 || poster.width < 32 || poster.width > 64) {
    throw new Error(`Library poster is ${poster.width}x${poster.height}`)
  }
  results.poster = poster
  await noOverflow('/library list')

  // Posters beside each other are equally tall, with their titles and their
  // facts starting on one line, whatever each has to say.
  const twoLines = 'A title long enough to need more than the two lines that a card of any size gives its title'
  const libraryRead = (url) => url.pathname.endsWith('/api/v1/library')
  await page.route(libraryRead, async (route) => {
    const answer = await route.fetch()
    const body = await answer.json()
    const [one] = body.items
    const shapes = [{}, { title: twoLines }, { monitored: false }, { title: 'Short', year: 2001 }]
    body.items = shapes.map((shape, at) => ({ ...one, ...shape, key: `card-${at}`, target: `${one.owner}/card-${at}` }))
    body.total = body.items.length
    await route.fulfill({ json: body, response: answer })
  })
  await open(page, `${stack.solarr}/library?view=poster`)
  const posters = page.getByTestId('library-targets-posters')
  await posters.getByRole('link', { name: twoLines }).waitFor()
  const measureCards = () => posters.locator('> li').evaluateAll((all) =>
    all.map((card) => {
      // From the grid's own top: focusing a title scrolls the page.
      const from = card.parentElement.getBoundingClientRect().top
      const { bottom, top } = card.getBoundingClientRect()
      const line = (found) => found.getBoundingClientRect().top - from
      return { bottom: bottom - from, facts: line(card.querySelector('[data-row-facts]')), title: line(card.querySelector('span[title]')), top: top - from }
    }),
  )
  const cards = await measureCards()
  const beside = cards.filter((card) => Math.abs(card.top - cards[0].top) < 1)
  if (beside.length < 2) throw new Error(`no two posters stand beside each other: ${JSON.stringify(cards)}`)
  for (const card of cards) {
    const neighbour = cards.find((other) => Math.abs(other.top - card.top) < 1)
    for (const edge of ['bottom', 'facts', 'title']) {
      if (Math.abs(card[edge] - neighbour[edge]) > 1) throw new Error(`posters are off line at their ${edge}: ${JSON.stringify(cards)}`)
    }
  }
  results.posters = cards
  // Focus shows the whole of a title that is cut short, and moves no card.
  const cut = posters.getByRole('link', { name: twoLines })
  await cut.focus()
  if (await cut.evaluate((link) => getComputedStyle(link.parentElement).overflow !== 'visible')) {
    throw new Error('a focused poster title stays cut short')
  }
  const focused = await measureCards()
  if (focused.some((card, at) => Object.keys(card).some((edge) => Math.abs(card[edge] - cards[at][edge]) > 1))) throw new Error(`focusing a title moved the posters: ${JSON.stringify({ cards, focused })}`)
  await noOverflow('/library posters')
  await page.unroute(libraryRead)
  await open(page, `${stack.solarr}/library?view=list`)

  const filter = async (label) => {
    const toggle = page.getByRole('button', { name: /^Filters/ })
    if (phone && (await toggle.getAttribute('aria-expanded')) === 'false') await toggle.click()
    return box(page.getByText(label, { exact: true, selector: 'span' }).first().locator('xpath=..'))
  }
  const mediaTabs = page.getByRole('tablist', { name: 'Media type' })
  await mediaTabs.waitFor()
  const mediaTabsBox = await box(mediaTabs)
  fieldFits('Library Media type tablist', mediaTabsBox, listBox)
  if (await mediaTabs.evaluate((node) => node.scrollWidth > node.clientWidth + 1)) {
    throw new Error('Library Media type tablist overflows horizontally')
  }
  results['tablist:Media type'] = mediaTabsBox
  for (const label of ['Monitoring', 'Order']) {
    const field = await filter(label)
    fieldFits(`Library ${label}`, field, listBox)
    if (!phone && field.width < 160) throw new Error(`Library ${label} is only ${field.width}px wide`)
    results[`filter:${label}`] = field
  }

  for (const [route, label] of [['/queue', 'State'], ['/history', 'Event']]) {
    await open(page, `${stack.solarr}${route}`)
    const main = await box(page.locator('main'))
    const field = await box(page.getByText(label, { exact: true, selector: 'span' }).first().locator('xpath=..'))
    fieldFits(`${route} ${label}`, field, { width: main.width - 48 })
    if (!phone && field.width < 160) throw new Error(`${route} ${label} is only ${field.width}px wide`)
    results[`filter:${route}`] = field
    await noOverflow(route)
  }

  // A title long enough to crowd its table stays readable rather than collapsing
  // to a sliver. With no spaces to wrap at, it must still break inside its cell.
  const long = 'A.very.long.dotted.episode.title.'.repeat(8)
  await page.route('**/api/v1/library/tv/bounded-series**', async (route) => {
    if (route.request().method() !== 'GET') return route.fallback()
    const answer = await route.fetch()
    const json = await answer.json()
    if (Array.isArray(json.items) && json.items.length > 0) json.items[0].label = long
    return route.fulfill({ json, response: answer })
  })
  await open(page, `${stack.solarr}/library/tv/bounded-series`)
  const cover = await box(page.locator('[data-poster]').first())
  if (Math.abs(cover.width / cover.height - 2 / 3) > 0.05 || cover.width < 96 || cover.width > 160) {
    throw new Error(`title page poster is ${cover.width}x${cover.height}`)
  }
  results.titlePoster = cover
  // Every season starts folded; the first item is in season 1.
  const season = page.getByRole('button', { name: /^Season 1\b/ }).first()
  await season.waitFor()
  if ((await season.getAttribute('aria-expanded')) === 'false') await season.click()
  const cell = await box(page.getByText(long).locator('visible=true').first())
  if (cell.width < (phone ? 160 : 192)) throw new Error(`a long item title is only ${cell.width}px wide`)
  const text = page.getByText(long).locator('visible=true').first()
  if (await text.evaluate((node) => node.scrollWidth > node.clientWidth + 1)) throw new Error('a long item title overflows its cell')
  if (cell.height < 40) throw new Error(`a long item title did not wrap: ${cell.height}px tall`)
  results.longTitle = cell
  await noOverflow('title page')
  await page.unroute('**/api/v1/library/tv/bounded-series**')
  // Other table cells holding a value with no spaces: it wraps inside the cell
  // rather than widening the table past the page.
  const unbroken = 'An.unbroken.dotted.value.'.repeat(12)
  const blockedRelease = {
    acquisition: null, created: '2026-10-01T12:00:00Z', id: '1', indexer: 'Indexer', info_hash: null, item_labels: [], item_summary: '', items: [],
    key: 'bounded', owner: 'tv', protocol: 'torrent', quality: null, reason: unbroken,
    release_title: 'Some.Release', size: 1024, target: 'tv/bounded', title: 'Bounded',
  }
  const scan = {
    age_days: 90, completed: '2026-10-01T12:00:00Z', created: '2026-10-01T12:00:00Z', expires_at: null,
    id: 'unbroken-scan', instance_key: 'unbroken-server', job_id: 1, message: '', row_count: 1, state: 'completed', user_count: 1,
  }
  const mediaServer = { config_schema_version: 1, configuration: {}, enabled: true, key: 'unbroken-server', message: null, name: 'Server', notification_events: null, plugin_id: 'verify', provenance: 'native', status: 'available', tag_ids: [] }
  const cleanupCandidate = {
    added_at: '2026-01-01T00:00:00Z', age_days: 300, excluded: false, external_id: null, file_count: 1, match_reason: 'tmdb',
    preset: 'movies', reason: 'never watched', size_bytes: 1024, status: 'candidate', target: { key: 'unbroken', owner: 'movie' }, title: unbroken,
  }
  const cleanupReads = (url) => {
    const path = new URL(url).pathname
    if (path === '/api/v1/cleanup/scans') return { scans: [scan] }
    if (path === `/api/v1/cleanup/scans/${scan.id}`) return scan
    if (path === '/api/v1/cleanup/candidates') return { items: [cleanupCandidate], limit: 50, offset: 0, scan, total: 1 }
    return undefined
  }
  const wantedRow = {
    cutoff_unmet: 0, key: 'unbroken', kind: 'series', missing: 3, only: null, owner: 'tv',
    profile: 'web', profile_name: 'HD-1080p', target: 'tv/unbroken', title: unbroken,
  }
  const cells = [
    ['/blocklist', [['**/api/v1/blocklist**', { items: [blockedRelease], page: 1, page_size: 25, pages: 1, total: 1 }]]],
    ['/settings/indexers', [['**/api/v1/indexers', [{ config_schema_version: 1, configuration: {}, enabled: true, key: 'unbroken', message: null, name: unbroken, notification_events: null, plugin_id: 'verify', provenance: 'native', status: 'ok', tag_ids: [] }]]]],
    ['/wanted', [['**/api/v1/wanted-titles**', { items: [wantedRow], page: 1, page_size: 50, pages: 1, total: 1 }]]],
    ['/cleanup', [['**/api/v1/media-servers', [mediaServer]], ['**/api/v1/cleanup/**', cleanupReads]]],
  ]
  // Every page is measured before any failure is reported, so one run says which widen.
  const widened = []
  for (const [route, stubs] of cells) {
    for (const [pattern, json] of stubs) {
      await page.route(pattern, (fulfilled) => {
        const body = typeof json === 'function' ? json(fulfilled.request().url()) : json
        return fulfilled.request().method() === 'GET' && body !== undefined ? fulfilled.fulfill({ json: body }) : fulfilled.fallback()
      })
    }
    await open(page, `${stack.solarr}${route}`)
    // Exact: a screen-reader-only label may name the same title among other words.
    const value = page.getByText(unbroken, { exact: true }).locator('visible=true').first()
    const found = await box(value)
    const measured = await value.evaluate((node) => {
      // Measured against the cell: an inline span's own scroll sizes are always 0.
      const table = node.closest('table')
      const holder = table?.parentElement
      const valueRight = node.getBoundingClientRect().right
      const cellRight = (node.closest('td') ?? node.parentElement).getBoundingClientRect().right
      return {
        cellRight,
        overflowsCell: valueRight > cellRight + 1,
        valueRight,
        tableWidth: table?.getBoundingClientRect().width ?? null,
        holderWidth: holder?.clientWidth ?? null,
      }
    })
    results[`unbroken:${route}`] = { ...found, ...measured }
    if (measured.overflowsCell) widened.push(`an unbroken value overflows its cell on ${route}`)
    if (measured.tableWidth !== null && measured.tableWidth > measured.holderWidth + 1) {
      widened.push(`an unbroken value widens the table on ${route}: ${measured.tableWidth}px in ${measured.holderWidth}px`)
    }
    if (found.height < 40) widened.push(`an unbroken value did not wrap on ${route}: ${found.height}px tall`)
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) widened.push(`${route} overflows sideways`)
    for (const [pattern] of stubs) await page.unroute(pattern)
  }
  if (widened.length > 0) throw new Error(widened.join('; '))
  await page.screenshot({ path: `${outDirectory}/row-geometry.png`, animations: 'disabled' })

  // The fixed viewports sit far from the breakpoint, so measure either side of it.
  if (!phone) {
    const size = page.viewportSize()
    for (const [width, wide] of [[639, false], [640, true]]) {
      await page.setViewportSize({ width, height: 900 })
      const placed = (beside, text, where) => {
        if (sideBySide(beside, text) !== wide) throw new Error(`${where} at ${width}px: ${JSON.stringify({ beside, text })}`)
      }
      for (const pattern of Object.keys(stubs)) {
        await page.route(pattern, (route) => (
          route.request().method() === 'GET' || pattern.endsWith('/batch')
            ? route.fulfill({ json: stubs[pattern] })
            : route.fallback()
        ))
      }
      await open(page, `${stack.solarr}/discover?kind=movie&query=blade`)
      await page.getByTestId('request-search-results').locator('> *').first().waitFor()
      await noOverflow(`/discover at ${width}px`)
      for (const pattern of Object.keys(stubs)) await page.unroute(pattern)
      await open(page, `${stack.solarr}/library?view=list`)
      const libraryRow = page.getByTestId('library-targets').locator('> *').first()
      placed(
        await box(libraryRow.getByText('Monitored').first()),
        await box(libraryRow.getByRole('link').last()),
        'Library row monitoring',
      )
      await open(page, `${stack.solarr}/history`)
      const event = await box(page.getByText('Event', { exact: true, selector: 'span' }).first().locator('xpath=..'))
      const content = await box(page.locator('main'))
      if ((event.width >= (content.width - 48) * 0.9) === wide) throw new Error(`History Event is ${event.width}px of ${content.width}px at ${width}px`)
      results[`breakpoint:${width}`] = { event }
    }
    await page.setViewportSize(size)
  }
  return results
}

async function monitoringPreset(page) {
  const route = '/library/tv/bounded-series'
  await open(page, `${stack.solarr}${route}`)
  const group = page.getByRole('group', { name: 'Monitoring' })
  await group.waitFor()
  if (await group.getByRole('button').count() !== 2 ||
      await group.getByRole('button', { name: 'Missing existing items' }).count() !== 0) {
    throw new Error('equivalent Missing preset should be hidden on an all-missing catalog')
  }
  if (await page.getByRole('button', { name: 'Apply monitoring' }).count() !== 0 ||
      await page.getByText(/Saves immediately for this title/).count() !== 0) {
    throw new Error('monitoring still has Apply or its explanation')
  }
  const all = group.getByRole('button', { name: 'All existing items', pressed: true })
  await all.waitFor()
  await all.focus()
  await page.keyboard.press('Tab')
  const none = group.getByRole('button', { name: 'None' })
  if (!await none.evaluate((node) => node === document.activeElement)) {
    throw new Error('Tab did not skip the hidden Missing preset')
  }
  const committed = page.waitForResponse((response) =>
    response.request().method() === 'PUT' &&
    new URL(response.url()).pathname.endsWith('/api/v1/library/tv/bounded-series/monitoring'),
  )
  await page.keyboard.press('Enter')
  const response = await committed
  if (!response.ok()) throw new Error(`monitoring preset failed with ${response.status()}`)
  const receipt = (await response.json()).monitoring
  if (receipt?.preset !== 'none' || receipt?.target_monitored !== false ||
      receipt?.item_count !== 160 || receipt?.monitored_item_count !== 0) {
    throw new Error(`monitoring receipt has incorrect state: ${JSON.stringify(receipt)}`)
  }
  await group.getByRole('button', { name: 'None', pressed: true }).waitFor()
  const toast = page.getByRole('status').filter({ hasText: 'Monitoring saved.' })
  await toast.waitFor()
  await page.screenshot({ path: `${outDirectory}/monitoring-toast.png` })
  await toast.waitFor({ state: 'hidden', timeout: 8000 })
  await group.getByRole('button', { name: 'None', pressed: true }).waitFor()
  await page.reload()
  await group.getByRole('button', { name: 'None', pressed: true }).waitFor()
  if (await page.getByText(/Current monitoring:/).count() !== 0) throw new Error('monitoring description remains')
  await group.getByRole('button', { name: 'All existing items' }).click()
  await group.getByRole('button', { name: 'All existing items', pressed: true }).waitFor()
  await page.screenshot({ path: `${outDirectory}/monitoring-selected.png` })
  const more = page.getByRole('button', { name: 'More actions for Bounded Series', exact: true })
  const moreBox = await more.boundingBox()
  const monitoringBox = await group.boundingBox()
  const panelBox = await page.getByRole('region', { name: 'Bounded Series', exact: true }).boundingBox()
  const isPhone = page.viewportSize().width < 640
  if (!moreBox || !monitoringBox || !panelBox ||
      moreBox.y >= monitoringBox.y ||
      (!isPhone && Math.abs(moreBox.x + moreBox.width - (panelBox.x + panelBox.width)) > 32)) {
    throw new Error('the title menu is not at the top-right of the media panel')
  }
  await more.focus()
  await page.keyboard.press('Enter')
  await page.getByRole('menuitem', { name: 'Remove' }).focus()
  await page.keyboard.press('Enter')
  await page.getByRole('dialog').waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('dialog').waitFor({ state: 'hidden' })
  if (!await more.evaluate((node) => node === document.activeElement)) {
    throw new Error('Removal cancellation did not restore focus')
  }
  return { route, receipt, removalCancelled: true }
}

/** Downloads selection stays actionable while a synthetic long queue scrolls. */
async function queueSelection(page) {
  const rows = Array.from({ length: 40 }, (_, index) => {
    const number = index + 1
    return {
      download_client: 'browser-fixture',
      files: [],
      import_failures: [],
      id: `acq-${number}`,
      indexer: 'browser-fixture',
      item_labels: [`Episode ${number}`],
      item_summary: `Episode ${number}`,
      items: [`s01e${String(number).padStart(2, '0')}`],
      key: 'bounded-series',
      message: 'transfer started',
      owner: 'tv',
      quality: 'webdl-1080p',
      rejections: [],
      release: {
        protocol: 'torrent',
        seeders: 12,
        size: 8_000_000_000,
        title: `Bounded.Series.S01E${String(number).padStart(2, '0')}.1080p.WEB-DL-GRP`,
      },
      state: 'grabbed',
      target: 'tv/bounded-series',
      title: `Queue title ${number}`,
    }
  })
  // One entry refused a long list of releases: the host's categories
  // summarise it, and the next step sits beside the summary.
  rows[2] = {
    ...rows[2],
    state: 'failed',
    rejections: [
      ...Array.from({ length: 38 }, (_, index) => ({
        category: 'not_upgrade',
        indexer: 'browser-fixture',
        reason: 'the present WEBDL-1080p file already meets the cutoff',
        title: `Bounded.Series.S01E03.Refused.${index}-GRP`,
      })),
      ...Array.from({ length: 4 }, (_, index) => ({
        category: 'blocklisted',
        indexer: 'browser-fixture',
        reason: 'release is blocklisted since 2026-10-01: fake',
        title: `Bounded.Series.S01E03.Blocked.${index}-GRP`,
      })),
    ],
  }
  const removals = []
  const queueReads = []
  await page.route('**/api/v1/queue**', async (route) => {
    const query = new URL(route.request().url()).searchParams
    const states = query.getAll('state')
    // The top-bar Activity panel also reads this endpoint, for its ten
    // active transfers. That is intentionally narrower than Downloads.
    const activityRead = query.get('page_size') === '10'
      && query.get('current') === 'true' && states.join() === 'grabbed'
    if (!activityRead) queueReads.push(states)
    // As the host answers: only the asked-for states, when any are asked.
    const listed = rows.filter((row) => states.length === 0 || states.includes(row.state))
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({ items: listed, page: 1, page_size: 50, pages: 1, total: listed.length }),
    })
  })
  await page.route('**/api/v1/acquisitions/acq-*/download**', async (route) => {
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        available: false,
        message: 'synthetic queue has no download client',
        state: null,
        telemetry: null,
      }),
    })
  })
  await page.route('**/api/v1/acquisitions/acq-*', async (route) => {
    const request = route.request()
    const requestUrl = new URL(request.url())
    if (request.method() !== 'DELETE') return route.fallback()
    const id = requestUrl.pathname.split('/').at(-1)
    removals.push(id)
    if (id === 'acq-20') {
      await route.fulfill({
        status: 409,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'controlled partial refusal' }),
      })
      return
    }
    const row = rows.find((candidate) => candidate.id === id)
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({ acquisition: row, deleted_data: false, detached: '', left_behind: '', removed: true }),
    })
  })

  await open(page, `${stack.solarr}/queue`)
  const toolbar = page.getByRole('region', { name: 'Clear the selected entries' })
  const header = page.locator('header')
  const first = page.getByRole('checkbox', { name: 'Select Queue title 1 — Episode 1', exact: true })
  const middle = page.getByRole('checkbox', { name: 'Select Queue title 20 — Episode 20', exact: true })
  // Idle, the toolbar has no hint and no height.
  await toolbar.waitFor({ state: 'attached' })
  await first.waitFor()
  // A failed row must actually reach the page, even if an active-only read
  // happens to have the Activity panel's query shape.
  await page.getByRole('checkbox', { name: 'Select Queue title 3 — Episode 3', exact: true }).waitFor()
  const inactiveBox = await toolbar.boundingBox()
  const firstRowBefore = await first.evaluate((node) => {
    const row = node.closest('tr, li')?.getBoundingClientRect()
    return row ? { height: row.height, x: row.x, y: row.y + scrollY + (document.querySelector('[data-scroll-restoration-id="page"]')?.scrollTop ?? 0) } : undefined
  })
  if (!inactiveBox || !firstRowBefore) throw new Error('queue selection geometry was unavailable')
  // Downloads opens on unfinished work, filtered by the host.
  if (queueReads.length === 0 || !queueReads.every((states) => states.join() === 'grabbed,failed')) {
    throw new Error(`default Downloads read did not ask for unfinished work: ${JSON.stringify(queueReads)}`)
  }

  // One visible next step and an overflow per row: both are at least
  // 24px targets, the menu opens, arrows and closes by keyboard, and focus
  // returns to its trigger.
  const rowImport = page.getByRole('button', { name: 'Import Queue title 1 — Episode 1', exact: true })
  const rowMore = page.getByRole('button', { name: 'More actions for Queue title 1 — Episode 1', exact: true })
  for (const control of [rowImport, rowMore]) {
    const box = await control.boundingBox()
    if (!box || box.width < 24 || box.height < 24) {
      throw new Error(`row action target is smaller than 24px: ${JSON.stringify(box)}`)
    }
  }
  if (await page.getByRole('button', { name: /^(Retry|Remove|Block release:) Queue title 1/ }).count() !== 0) {
    throw new Error('secondary row actions are still visible outside the overflow')
  }
  await rowMore.focus()
  await page.keyboard.press('Enter')
  const rowMenu = page.getByRole('menu', { name: 'More actions for Queue title 1 — Episode 1' })
  await rowMenu.waitFor()
  const menuItems = await rowMenu.getByRole('menuitem').allTextContents()
  if (menuItems.join('|') !== 'Retry|Block release|Remove') {
    throw new Error(`row overflow lists unexpected actions: ${JSON.stringify(menuItems)}`)
  }
  await page.keyboard.press('ArrowDown')
  if (!await rowMenu.getByRole('menuitem', { name: 'Block release' }).evaluate((node) => node === document.activeElement)) {
    throw new Error('ArrowDown did not move through the row overflow')
  }
  const menuBox = await rowMenu.boundingBox()
  if (!menuBox || menuBox.x < 0 || menuBox.x + menuBox.width > viewport.width) {
    throw new Error(`row overflow menu leaves the viewport: ${JSON.stringify(menuBox)}`)
  }
  await page.screenshot({ path: `${outDirectory}/queue-row-menu.png`, animations: 'disabled' })
  await page.keyboard.press('Escape')
  await rowMenu.waitFor({ state: 'hidden' })
  await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === 'More actions for Queue title 1 — Episode 1')
  await page.keyboard.press('Enter')
  await rowMenu.waitFor()
  await page.keyboard.press('End')
  await page.keyboard.press('Enter')
  const rowRemoval = page.getByRole('dialog', { name: /Remove Queue title 1 — Episode 1/ })
  await rowRemoval.waitFor()
  await page.keyboard.press('Escape')
  await rowRemoval.waitFor({ state: 'hidden' })
  await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === 'More actions for Queue title 1 — Episode 1')
  if (removals.length !== 0) throw new Error('cancelling a row removal sent a removal')

  await first.focus()
  await page.keyboard.press('Space')
  if (!await first.isChecked() || !await first.evaluate((node) => node === document.activeElement)) {
    throw new Error('keyboard selection changed focus or did not select the first row')
  }
  await settleSelection(toolbar)
  const activeBox = await toolbar.boundingBox()
  const firstRowAfter = await first.evaluate((node) => {
    const row = node.closest('tr, li')?.getBoundingClientRect()
    return row ? { height: row.height, x: row.x, y: row.y + scrollY + (document.querySelector('[data-scroll-restoration-id="page"]')?.scrollTop ?? 0) } : undefined
  })
  if (!activeBox || !firstRowAfter ||
      inactiveBox.height > 1 || activeBox.y + activeBox.height > viewport.height) {
    throw new Error(`selection hint was bulky or actions were clipped: ${JSON.stringify({ inactiveBox, activeBox, firstRowBefore, firstRowAfter })}`)
  }

  await middle.evaluate((node) => node.scrollIntoView({ block: 'center' }))
  await selectionReach(page, 'queue', toolbar, await middle.evaluate((node) => node.closest('tr, li')?.getBoundingClientRect().toJSON()))
  await middle.focus()
  await page.keyboard.press('Space')
  await toolbar.getByText('2 entries selected').waitFor()
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) {
    throw new Error('queue selection introduced document-level horizontal overflow')
  }

  // Tab from the toolbar's last action. Block selected was added after Remove
  // them (1c41391), so tabbing from Remove now reaches Block selected first.
  const remove = toolbar.getByRole('button', { name: 'Remove them' })
  const lastAction = toolbar.getByRole('button', { name: 'Block selected' })
  await lastAction.focus()
  await page.keyboard.press('Tab')
  const rowsRegion = page.getByRole('region', { name: 'Download entries' })
  if (!await first.evaluate((node) => node === document.activeElement)) {
    if (!await rowsRegion.evaluate((node) => node === document.activeElement)) {
      throw new Error('Tab from selection actions did not reach the queue rows')
    }
    await page.keyboard.press('Tab')
  }
  if (!await first.evaluate((node) => node === document.activeElement)) {
    throw new Error('Tab from the queue scroll region did not reach the first row')
  }
  const focusedRow = await first.evaluate((node) => node.closest('tr, li')?.getBoundingClientRect().toJSON())
  const focusedToolbar = await toolbar.boundingBox()
  if (!focusedRow || !focusedToolbar || focusedRow.y < focusedToolbar.y + focusedToolbar.height - 1) {
    throw new Error(`focused queue row is hidden by sticky actions: ${JSON.stringify({ focusedRow, focusedToolbar })}`)
  }

  await toolbar.getByRole('button', { name: 'Clear the selection' }).focus()
  await page.keyboard.press('Enter')
  if (!await toolbar.evaluate((node) => node === document.activeElement)) throw new Error('clearing selection lost keyboard focus')
  await toolbar.locator(':scope > [aria-hidden="true"]').waitFor({ state: 'attached' })
  if (await toolbar.getByRole('button').count() !== 0) {
    throw new Error('selection actions remained reachable after clearing')
  }

  await first.focus()
  await page.keyboard.press('Space')
  await middle.evaluate((node) => node.scrollIntoView({ block: 'center' }))
  await middle.focus()
  await page.keyboard.press('Space')
  await remove.focus()
  await page.keyboard.press('Enter')
  let dialog = page.getByRole('dialog', { name: /Remove 2 entries from the queue/ })
  await dialog.waitFor()
  const deleteData = dialog.getByRole('checkbox', { name: 'Delete the downloaded data as well' })
  if (await deleteData.isChecked()) throw new Error('downloaded-data deletion was not opt-in')
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'hidden' })
  if (!await remove.evaluate((node) => node === document.activeElement) || removals.length !== 0) {
    throw new Error('confirmation cancellation changed the queue or failed to restore focus')
  }

  await page.keyboard.press('Enter')
  dialog = page.getByRole('dialog', { name: /Remove 2 entries from the queue/ })
  await dialog.getByRole('button', { name: 'Remove them' }).click()
  await page.getByText('1 of 2 entries were removed.').waitFor()
  await page.getByText('Queue title 20 — Episode 20: controlled partial refusal').waitFor()
  if (!removals.includes('acq-1') || !removals.includes('acq-20')) {
    throw new Error(`partial removal did not attempt every selected entry: ${JSON.stringify(removals)}`)
  }
  await page.screenshot({ path: `${outDirectory}/queue-selection.png`, animations: 'disabled' })

  // The refusal summary is one line; every release, grouped by reason, is in
  // the Detail cell's details dialog. A phone card keeps the detail
  // column behind the card's own disclosure.
  const summary = page.getByTestId('queue-rejection-summary-acq-3')
  if (!await summary.isVisible()) {
    await summary.locator('xpath=ancestor::details[1]/summary').click()
  }
  await summary.scrollIntoViewIfNeeded()
  const summaryText = (await summary.innerText()).replace(/\s+/g, ' ').trim()
  if (!/^38 not an upgrade\W+4 blocklisted$/.test(summaryText)) {
    throw new Error(`refused releases were not summarised by category: ${JSON.stringify(summaryText)}`)
  }
  if (await page.getByTestId('queue-rejections-acq-3').count() !== 0) {
    throw new Error('the full refused-release list is shown before it is asked for')
  }
  if (await page.getByRole('button', { name: /^Search by hand/ }).count() !== 0) {
    throw new Error('Search by hand is a button outside the row overflow')
  }
  await page.getByRole('button', { name: 'Details for Queue title 3 — Episode 3' }).click()
  const refusals = page.getByRole('dialog', { name: 'Download details' })
  const reasons = refusals.getByTestId('queue-rejections-acq-3')
  await reasons.waitFor()
  await refusals.getByRole('link', { name: 'Review quality profiles' }).waitFor()
  const reasonCount = await reasons.getByText('the present WEBDL-1080p file already meets the cutoff').count()
  if (reasonCount !== 1) {
    throw new Error(`a repeated refusal reason is not stated once: ${reasonCount}`)
  }
  // Measured once its entering transition has settled.
  await page.waitForFunction(() => !document.querySelector('[data-entering]'))
  await refusals.evaluate((dialog) => Promise.all(document.getAnimations()
    .filter((animation) => {
      const target = animation.effect?.target
      return target instanceof Element && target.contains(dialog)
        && animation.effect?.getTiming().iterations !== Infinity
    })
    .map((animation) => animation.finished)))
  const refusalsBox = await refusals.boundingBox()
  if (!refusalsBox || refusalsBox.y < 0 || refusalsBox.y + refusalsBox.height > viewport.height) {
    throw new Error(`the details dialog leaves the viewport: ${JSON.stringify(refusalsBox)}`)
  }
  await page.screenshot({ path: `${outDirectory}/queue-rejections.png`, animations: 'disabled' })
  await page.keyboard.press('Escape')
  await refusals.waitFor({ state: 'hidden' })
  const rejectedMore = page.getByRole('button', { name: 'More actions for Queue title 3 — Episode 3' })
  await rejectedMore.focus()
  await page.keyboard.press('Enter')
  const rejectedMenu = page.getByRole('menu', { name: 'More actions for Queue title 3 — Episode 3' })
  await rejectedMenu.getByRole('menuitem', { name: 'Search by hand' }).click()
  const manual = page.getByRole('dialog', { name: 'Search by hand for Queue title 3 — Episode 3' })
  await manual.waitFor()
  const manualBox = await manual.boundingBox()
  if (!manualBox || manualBox.x < 0 || manualBox.x + manualBox.width > viewport.width) {
    throw new Error(`the manual search dialog leaves the viewport: ${JSON.stringify(manualBox)}`)
  }
  await page.keyboard.press('Escape')
  await manual.waitFor({ state: 'hidden' })
  if (!await rejectedMore.evaluate((node) => node === document.activeElement)) {
    throw new Error('closing the manual search did not return focus to the row overflow')
  }
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) {
    throw new Error('the refusal summary introduced horizontal overflow')
  }

  // The pseudo-locale deliberately lengthens the same labels. Its inactive
  // hint must remain compact at the narrowest supported width, and activating
  // the toolbar must preserve keyboard focus when the controls wrap.
  await open(page, `${stack.solarr}/queue?locale=en-XA`)
  const pseudoToolbar = page.getByTestId('selection-toolbar')
  // Fixture titles stay English; the pseudo-locale lengthens the label around them.
  const pseudoFirst = page.getByRole('checkbox', { name: /Queue title 1 — / })
  await pseudoToolbar.waitFor({ state: 'attached' })
  await pseudoFirst.waitFor()
  const pseudoInactive = await pseudoToolbar.boundingBox()
  const pseudoRowBefore = await pseudoFirst.evaluate((node) => {
    const row = node.closest('tr, li')?.getBoundingClientRect()
    return row ? { height: row.height, x: row.x, y: row.y + scrollY + (document.querySelector('[data-scroll-restoration-id="page"]')?.scrollTop ?? 0) } : undefined
  })
  await pseudoFirst.focus()
  await page.keyboard.press('Space')
  await settleSelection(pseudoToolbar)
  const pseudoActive = await pseudoToolbar.boundingBox()
  const pseudoRowAfter = await pseudoFirst.evaluate((node) => {
    const row = node.closest('tr, li')?.getBoundingClientRect()
    return row ? { height: row.height, x: row.x, y: row.y + scrollY + (document.querySelector('[data-scroll-restoration-id="page"]')?.scrollTop ?? 0) } : undefined
  })
  if (!pseudoInactive || !pseudoActive || !pseudoRowBefore || !pseudoRowAfter ||
      pseudoInactive.height > 1 ||
      !await pseudoFirst.evaluate((node) => node === document.activeElement) ||
      await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) {
    throw new Error(`pseudo-localized hint was bulky or selection lost focus/overflowed: ${JSON.stringify({ pseudoInactive, pseudoActive, pseudoRowBefore, pseudoRowAfter })}`)
  }
  await page.screenshot({ path: `${outDirectory}/queue-selection-pseudo.png`, animations: 'disabled' })
  return {
    cancellation: true,
    clear: true,
    keyboard: true,
    longQueue: rows.length,
    partialFailure: true,
    pseudoLocale: true,
    rejectionSummary: true,
    rowActions: true,
    viewport: viewportName,
  }
}

/**
 * Existing files are scanned, reviewed, corrected and imported by keyboard.
 *
 * Real files on the host's disk: the claim is that the source survives, the
 * destination is the one previewed, a second file for the same item is refused
 * rather than overwriting, and a repeated import changes nothing.
 */
async function manualImport(page) {
  const library = process.env.WEB_VERIFY_LIBRARY
  if (!library) throw new Error('manual import needs WEB_VERIFY_LIBRARY')
  const created = await fetch(`${stack.solarr}/api/v1/movies`, {
    method: 'POST',
    headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
    body: JSON.stringify({ key: 'verify-import', title: 'Verify Import Movie', year: 2001, editions: [{ key: 'default', is_default: true }] }),
  })
  if (!created.ok) throw new Error(`movie seed failed: ${created.status}`)
  const source = `${library}/import-source`
  mkdirSync(`${source}/extras`, { recursive: true })
  const matched = `${source}/Verify.Import.Movie.2001.1080p.BluRay.mkv`
  writeFileSync(matched, 'matched bytes')
  writeFileSync(`${source}/extras/unknown-clip.mp4`, 'unmatched bytes')
  const destination = `${library}/Verify Import Movie (2001)/Verify Import Movie (2001).mkv`

  await open(page, `${stack.solarr}/import`)
  await page.getByLabel('Folder to scan').fill(`${library}/does-not-exist`)
  await page.keyboard.press('Enter')
  await page.getByText('folder does not exist', { exact: true }).waitFor()

  const folder = page.getByLabel('Folder to scan')
  await folder.fill(source)
  await folder.focus()
  await page.keyboard.press('Enter')
  await page.getByRole('heading', { name: 'Review files', exact: true }).waitFor()
  // One line per group, with the folder its files go to; the rest is a fold away.
  await page.getByText(`${library}/Verify Import Movie (2001)`, { exact: true }).waitFor()
  await page.getByRole('region', { name: 'Ready to import', exact: true }).getByRole('button', { name: /^Movies/ }).click()
  await page.getByRole('button', { name: 'Details and match for Verify.Import.Movie.2001.1080p.BluRay.mkv', exact: true }).click()
  await page.getByText(destination, { exact: true }).waitFor()
  const matchedBox = page.getByRole('checkbox', { name: 'Import Verify.Import.Movie.2001.1080p.BluRay.mkv', exact: true })
  if (!await matchedBox.isChecked()) throw new Error('the matched file was not preselected')
  if (!await page.getByRole('checkbox', { name: 'Import extras/unknown-clip.mp4', exact: true }).isDisabled()) {
    throw new Error('an unmatched file was importable before a person chose a match')
  }

  await page.getByRole('button', { name: 'Details and match for extras/unknown-clip.mp4', exact: true }).focus()
  await page.keyboard.press('Enter')
  const search = page.getByLabel('Find a library title')
  await search.focus()
  await page.keyboard.type('Verify Import')
  await page.getByRole('option', { name: /Verify Import Movie \(2001\)/ }).waitFor()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  const item = page.getByRole('checkbox', { name: 'Verify Import Movie', exact: true })
  await item.waitFor()
  await item.focus()
  await page.keyboard.press('Space')
  await page.getByRole('button', { name: 'Use this match', exact: true }).focus()
  await page.keyboard.press('Enter')
  // Two files for one item: the preview already names the second destination.
  await page.getByText(`${library}/Verify Import Movie (2001)/Verify Import Movie (2001).mp4`, { exact: true }).waitFor()

  const importButton = page.getByRole('button', { name: 'Import 2 files', exact: true })
  await importButton.focus()
  await page.keyboard.press('Enter')
  await page.getByText('Imported 1 file, already imported 0, failed 1.', { exact: true }).waitFor()
  if (readFileSync(destination, 'utf8') !== 'matched bytes') throw new Error('destination bytes differ')
  if (!existsSync(matched) || !existsSync(`${source}/extras/unknown-clip.mp4`)) throw new Error('a source file was changed')
  if (existsSync(`${library}/Verify Import Movie (2001)/Verify Import Movie (2001).mp4`)) {
    throw new Error('the second file was imported over the item that already had one')
  }
  await page.getByText(/already has a file at/).waitFor()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)
  if (overflow) throw new Error('import review overflows viewport')
  await page.screenshot({ path: `${outDirectory}/manual-import.png`, animations: 'disabled', fullPage: true })

  const files = await native('/item-files?target=movie/verify-import')
  if (files.length !== 1 || files[0].path !== destination) throw new Error(`unexpected item files: ${JSON.stringify(files)}`)
  return { destination, keyboard: true, refusedSecondFile: true, sourcePreserved: true }
}

/** Library removal remains reachable, explicit and retryable through an empty result. */
async function libraryRemoval(page) {
  let rows = Array.from({ length: 24 }, (_, index) => {
    const number = index + 1
    return {
      details: null,
      file_count: 0,
      item_count: 1,
      key: `title-${number}`,
      kind: 'movie',
      missing_count: 1,
      monitored: true,
      owner: 'movie',
      poster: false,
      target: `movie/title-${number}`,
      title: `Library title ${number}`,
      year: 2000 + number,
    }
  })
  const requests = []
  const fileRequests = []
  const titleRequests = []
  // Removals as the host keeps them. While held, the first one stays part-way.
  const removals = []
  let held = true
  let detailFile = true
  let detailExists = true
  const detail = () => ({
    aired: null,
    assigned_profile: null,
    release: null,
    details: { added: '2026-09-25T10:00:00Z', monitored: true, path: '/media/detail-show' },
    effective_profile: 'any',
    file_count: detailFile ? 1 : 0,
    item_count: 1,
    items: [{
      acquisition: null,
      dated: null,
      file: detailFile ? {
        format_score: 0,
        item: 's01e01',
        incomplete: false,
        parts: [],
        path: '/media/detail-show/s01e01.mkv',
        quality: 'webdl-1080p',
        release_title: 'Detail.Show.S01E01',
        revision: { is_repack: false, real: 0, version: 1 },
        size: 1_000_000,
        target: 'tv/detail-show',
      } : null,
      group: null,
      key: 's01e01',
      label: 'S01E01',
      monitored: true,
      ordering: [1],
      wanted_reason: detailFile ? null : 'no file is present',
    }],
    key: 'detail-show',
    kind: 'series',
    metadata: null,
    missing_count: detailFile ? 0 : 1,
    monitored: true,
    owner: 'tv',
    poster: false,
    tag_ids: [],
    target: 'tv/detail-show',
    title: 'Detail Show',
    year: 2026,
  })
  await page.route('**/api/v1/library**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.pathname === '/api/v1/library' && request.method() === 'GET') {
      await route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({ items: rows, page: 1, page_size: 50, pages: 1, total: rows.length }),
      })
      return
    }
    if (url.pathname === '/api/v1/library/tv/detail-show') {
      if (request.method() === 'GET') {
        await route.fulfill({
          status: detailExists ? 200 : 404,
          contentType: 'application/json',
          body: JSON.stringify(detailExists ? detail() : { detail: 'target no longer exists' }),
        })
        return
      }
    }
    await route.fallback()
  })
  /** What the host answers once a removal is over. */
  function finish(removal) {
    for (const [index, title] of removal.titles.entries()) {
      const detail = title.target === 'tv/detail-show'
      const refusal = detail
        ? removal.delete_files ? { path: '/media/detail-show/s01e01.mkv', error: 'controlled detail refusal' } : null
        : removal === removals[0] && index === removal.titles.length - 1
          ? { path: `/media/${title.key}.mkv`, error: 'read-only library mount' }
          : null
      title.state = refusal ? 'failed' : 'removed'
      title.error = refusal ? '1 managed file could not be deleted' : null
      title.failed_files = refusal
        ? [{ ...refusal, item: 'default', record_removed: false, removed: false, status: 'failed' }]
        : []
      if (refusal) continue
      if (detail) detailExists = false
      rows = rows.filter((row) => row.target !== title.target)
    }
    removal.state = 'finished'
    removal.ended = '2026-12-27T12:01:00Z'
    removal.removed = removal.titles.filter((title) => title.state === 'removed').length
    removal.failed = removal.total - removal.removed
  }
  await page.route('**/api/v1/library-removals', async (route) => {
    const request = route.request()
    if (request.method() === 'POST') {
      const body = request.postDataJSON()
      requests.push(body)
      if (body.targets.includes('tv/detail-show')) titleRequests.push(body.delete_files)
      const removal = {
        created: '2026-12-27T12:00:00Z',
        delete_files: body.delete_files,
        ended: null,
        failed: 0,
        id: `removal-${removals.length + 1}`,
        removed: 0,
        state: 'running',
        titles: body.targets.map((target) => {
          const [owner, key] = target.split('/')
          const title = target === 'tv/detail-show' ? 'Detail Show' : rows.find((row) => row.target === target)?.title
          return { error: null, failed_files: [], files_done: 0, files_total: 0, key, owner, state: 'pending', target, title }
        }),
        total: body.targets.length,
      }
      removals.push(removal)
      await route.fulfill({ status: 202, contentType: 'application/json', body: JSON.stringify(removal) })
      return
    }
    if (held) {
      const [first] = removals[0]?.titles ?? []
      if (first) Object.assign(first, { files_done: 40, files_total: 160, state: 'removing' })
    } else {
      for (const removal of removals) if (removal.state === 'running') finish(removal)
    }
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify(removals) })
  })
  await page.route('**/api/v1/item-files/tv/detail-show/s01e01**', async (route) => {
    const url = new URL(route.request().url())
    const deleteFile = url.searchParams.get('delete_file') === 'true'
    fileRequests.push(deleteFile)
    detailFile = false
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        error: null,
        item: 's01e01',
        path: '/media/detail-show/s01e01.mkv',
        record_removed: true,
        removed: true,
        status: deleteFile ? 'deleted' : 'preserved',
      }),
    })
  })

  async function reachableFileRemoval() {
    // Named by the item's label, not its key.
    const label = 'Remove file: S01E01'
    const action = page.getByRole('button', { name: label })
    const button = page.locator(`button[aria-label="${label}"]`)
    await button.waitFor({ state: 'attached' })
    if (!await button.isVisible()) {
      await button.locator('xpath=ancestor::details').locator('summary').click()
    }
    await action.waitFor()
    return action
  }

  await open(page, `${stack.solarr}/library`)
  const toolbar = page.getByRole('region', { name: 'Edit the selected titles' })
  const first = page.getByRole('checkbox', { name: 'Select Library title 1', exact: true })
  const last = page.getByRole('checkbox', { name: 'Select Library title 24', exact: true })
  // With nothing selected the toolbar shows no hint and has no height.
  await toolbar.waitFor({ state: 'attached' })
  await first.waitFor()
  const inactive = await toolbar.boundingBox()
  const rowBefore = await first.evaluate((node) => node.closest('li, tr')?.getBoundingClientRect().y + scrollY + (document.querySelector('[data-scroll-restoration-id="page"]')?.scrollTop ?? 0))
  await first.focus()
  await page.keyboard.press('Space')
  await settleSelection(toolbar)
  const active = await toolbar.boundingBox()
  const rowAfter = await first.evaluate((node) => node.closest('li, tr')?.getBoundingClientRect().y + scrollY + (document.querySelector('[data-scroll-restoration-id="page"]')?.scrollTop ?? 0))
  if (!inactive || !active || inactive.height > 1 || !await first.evaluate((node) => node === document.activeElement)) {
    throw new Error(`library hint was bulky or selection lost focus: ${JSON.stringify({ inactive, active, rowBefore, rowAfter })}`)
  }
  await last.evaluate((node) => node.scrollIntoView({ block: 'center' }))
  await last.focus()
  await page.keyboard.press('Space')
  await toolbar.getByText('2 titles selected').waitFor()
  await selectionReach(page, 'library', toolbar, await last.evaluate((node) => node.closest('li, tr')?.getBoundingClientRect().toJSON()))
  await toolbar.scrollIntoViewIfNeeded()

  const remove = toolbar.getByRole('button', { name: 'Remove selected' })
  await remove.click()
  let dialog = page.getByRole('dialog', { name: 'Remove these 2 titles from the library?' })
  await dialog.waitFor()
  await dialog.getByText('Library title 1').waitFor()
  await dialog.getByText('Library title 24').waitFor()
  const deleteFiles = dialog.getByRole('checkbox', { name: 'Also delete files from disk' })
  if (await deleteFiles.isChecked()) throw new Error('library disk deletion was not opt-in')
  await dialog.getByText('Also delete files from disk', { exact: true }).click()
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await remove.click()
  dialog = page.getByRole('dialog', { name: 'Remove these 2 titles from the library?' })
  if (await dialog.getByRole('checkbox', { name: 'Also delete files from disk' }).isChecked()) {
    throw new Error('library disk deletion did not reset after cancellation')
  }
  await dialog.getByRole('checkbox', { name: 'Also delete files from disk' }).focus()
  await page.keyboard.press('Space')
  await dialog.getByRole('button', { name: 'Remove 2 titles' }).click()
  // The host is still deleting: the notice follows it, the selection is free
  // again, and what is being removed cannot be chosen twice.
  await page.getByText('Removing 1 of 2 titles').waitFor()
  await page.getByText('Library title 1: 40 of 160 files deleted').waitFor()
  await toolbar.getByText('2 titles selected').waitFor({ state: 'detached' })
  await settleSelection(toolbar, { active: false })
  const emptied = await toolbar.boundingBox()
  if (!emptied || emptied.height > 1) {
    throw new Error(`the selection bar outlived the start of the removal: ${JSON.stringify(emptied)}`)
  }
  await page.getByText('Removing…', { exact: true }).first().waitFor()
  await page.screenshot({ path: `${outDirectory}/library-removal-started.png` })
  if (!await first.isDisabled() || !await last.isDisabled()) {
    throw new Error('titles being removed can still be selected')
  }
  const next = page.getByRole('checkbox', { name: 'Select Library title 5', exact: true })
  await next.focus()
  await page.keyboard.press('Space')
  await toolbar.getByText('1 title selected').waitFor()
  await settleSelection(toolbar)
  await page.screenshot({ path: `${outDirectory}/library-removal-running.png`, animations: 'disabled' })
  await toolbar.getByRole('button', { name: 'Remove selected' }).focus()
  await page.keyboard.press('Enter')
  dialog = page.getByRole('dialog', { name: 'Remove this title from the library?' })
  await dialog.getByRole('button', { name: 'Remove the title' }).focus()
  await page.keyboard.press('Enter')
  await page.getByText('Waiting to remove Library title 5').waitFor()
  if (JSON.stringify(requests.map((body) => body.targets)) !==
      JSON.stringify([['movie/title-1', 'movie/title-24'], ['movie/title-5']])) {
    throw new Error(`the second removal was not its own: ${JSON.stringify(requests)}`)
  }
  // It goes on without the page that started it, and the next one finds it.
  await page.reload({ waitUntil: 'domcontentloaded' })
  await page.getByText('Removing 1 of 2 titles').waitFor()
  await page.getByText('Waiting to remove Library title 5').waitFor()
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) {
    throw new Error('the removal notices introduced horizontal overflow')
  }
  await page.screenshot({ path: `${outDirectory}/library-removal-reloaded.png`, animations: 'disabled' })
  held = false
  await page.getByText('1 of 2 titles were removed.').waitFor()
  // A failed file is named by its path, not the internal item id.
  await page.getByText('/media/title-24.mkv: read-only library mount').waitFor()
  await page.getByText('Library title 5 was removed.').waitFor()
  await page.getByText('Library title 5 was removed.').waitFor({ state: 'detached' })
  await first.waitFor({ state: 'detached' })
  // What failed can be chosen and tried again.
  await last.evaluate((node) => node.scrollIntoView({ block: 'center' }))
  await last.focus()
  await page.keyboard.press('Space')
  await toolbar.getByText('1 title selected').waitFor()
  await settleSelection(toolbar)

  const middle = page.getByRole('checkbox', { name: 'Select Library title 15', exact: true })
  const middleRow = page.locator('li, tr').filter({ has: middle })
  const removePlace = await keepsPlace(page, 'removing the selection', toolbar, middleRow, async () => {
    await pressInPlace(page, toolbar.getByRole('button', { name: 'Remove selected' }))
    dialog = page.getByRole('dialog', { name: 'Remove this title from the library?' })
    await dialog.waitFor()
    // The first attempt's failure is still up, and must not be drawn over the dialog.
    // Compared as layers: a hit test skips the toasts, which are inert by now.
    const layers = await page.evaluate(() => {
      const layer = (node) => {
        for (let at = node; at; at = at.parentElement) {
          if (getComputedStyle(at).position === 'fixed') return Number(getComputedStyle(at).zIndex)
        }
        return Number.NaN
      }
      return { dialog: layer(document.querySelector('[role="dialog"]')), toasts: layer(document.getElementById('solarr-toasts')) }
    })
    if (!(layers.toasts < layers.dialog)) throw new Error(`the receipt covers the dialog: ${JSON.stringify(layers)}`)
    await dialog.getByRole('button', { name: 'Remove the title' }).click()
    await last.waitFor({ state: 'detached' })
    // The receipt is in view from down here, and can be put away.
    const receipt = page.getByText('Library title 24 was removed.')
    await receipt.waitFor()
    const box = await receipt.boundingBox()
    if (!box || box.y < 0 || box.y + box.height > viewport.height) throw new Error(`the removal receipt is out of view: ${JSON.stringify(box)}`)
    await page.screenshot({ path: `${outDirectory}/library-removal-receipt.png`, animations: 'disabled' })
    // The newest is last; the first attempt's failure waits to be put away itself.
    await page.getByRole('button', { name: 'Dismiss', exact: true }).last().click()
    await receipt.waitFor({ state: 'detached' })
    await page.getByRole('button', { name: 'Dismiss', exact: true }).click()
    await page.getByText('1 of 2 titles were removed.').waitFor({ state: 'detached' })
  })
  if (requests.at(-1)?.targets?.length !== 1 || requests.at(-1).targets[0] !== 'movie/title-24') {
    throw new Error(`retry included successful titles: ${JSON.stringify(requests.at(-1))}`)
  }

  await middle.focus()
  await page.keyboard.press('Space')
  await settleSelection(toolbar)
  const clearPlace = await keepsPlace(page, 'clearing the selection', toolbar, middleRow, () =>
    pressInPlace(page, toolbar.getByRole('button', { name: 'Clear the selection' })))

  await page.getByText('Select every title shown', { exact: true }).click()
  await settleSelection(toolbar)
  await toolbar.getByRole('button', { name: 'Remove selected' }).click()
  dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: /Remove \d+ titles/ }).click()
  // Removing every title leaves an empty library, not an empty filter result.
  await page.getByText('Nothing in the library yet', { exact: true }).waitFor()
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) {
    throw new Error('library removal introduced horizontal overflow')
  }
  await page.screenshot({ path: `${outDirectory}/library-removal-empty.png`, animations: 'disabled' })

  await open(page, `${stack.solarr}/library/tv/detail-show`)
  let fileRemove = await reachableFileRemoval()
  await fileRemove.click()
  dialog = page.getByRole('dialog', { name: 'Remove the file recorded for S01E01?' })
  let fileDelete = dialog.getByRole('checkbox', { name: 'Also delete file from disk' })
  if (await fileDelete.isChecked()) throw new Error('individual disk deletion was not opt-in')
  await dialog.getByText('Also delete file from disk', { exact: true }).click()
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await fileRemove.click()
  dialog = page.getByRole('dialog', { name: 'Remove the file recorded for S01E01?' })
  fileDelete = dialog.getByRole('checkbox', { name: 'Also delete file from disk' })
  if (await fileDelete.isChecked()) throw new Error('individual disk deletion did not reset')
  await dialog.getByRole('button', { name: 'Remove it' }).click()
  await page.getByText('The file was removed from Solarr. It remains on disk.').waitFor()
  await fileRemove.waitFor({ state: 'hidden' })

  detailFile = true
  await page.reload({ waitUntil: 'domcontentloaded' })
  fileRemove = await reachableFileRemoval()
  await fileRemove.click()
  dialog = page.getByRole('dialog', { name: 'Remove the file recorded for S01E01?' })
  fileDelete = dialog.getByRole('checkbox', { name: 'Also delete file from disk' })
  await fileDelete.focus()
  await page.keyboard.press('Space')
  await dialog.getByRole('button', { name: 'Remove it' }).click()
  await page.getByText('The file was removed and deleted from disk.').waitFor()
  if (JSON.stringify(fileRequests) !== JSON.stringify([false, true])) {
    throw new Error(`individual removal modes were not explicit: ${JSON.stringify(fileRequests)}`)
  }

  detailFile = true
  await page.reload({ waitUntil: 'domcontentloaded' })
  const removeTitle = async () => {
    await page.getByRole('button', { name: 'More actions for Detail Show', exact: true }).click()
    await page.getByRole('menuitem', { name: 'Remove' }).click()
  }
  await removeTitle()
  dialog = page.getByRole('dialog', { name: 'Remove Detail Show from the library?' })
  let titleDelete = dialog.getByRole('checkbox', { name: 'Also delete files from disk' })
  await dialog.getByText('Also delete files from disk', { exact: true }).click()
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await removeTitle()
  dialog = page.getByRole('dialog', { name: 'Remove Detail Show from the library?' })
  titleDelete = dialog.getByRole('checkbox', { name: 'Also delete files from disk' })
  if (await titleDelete.isChecked()) throw new Error('detail disk deletion did not reset')
  await titleDelete.focus()
  await page.keyboard.press('Space')
  await dialog.getByRole('button', { name: 'Remove it' }).click()
  // The library shows the way it goes; the title is still there to try again.
  await page.waitForURL((url) => url.pathname === '/library')
  await page.getByText('Detail Show was not removed.').waitFor()
  await page.getByText('/media/detail-show/s01e01.mkv: controlled detail refusal').waitFor()
  await open(page, `${stack.solarr}/library/tv/detail-show`)
  await removeTitle()
  dialog = page.getByRole('dialog', { name: 'Remove Detail Show from the library?' })
  if (await dialog.getByRole('checkbox', { name: 'Also delete files from disk' }).isChecked()) {
    throw new Error('detail deletion retry did not return to record-only mode')
  }
  await dialog.getByRole('button', { name: 'Remove it' }).click()
  await page.waitForURL((url) => url.pathname === '/library')
  await page.getByText('Detail Show was removed.').waitFor()
  if (JSON.stringify(titleRequests) !== JSON.stringify([true, false])) {
    throw new Error(`detail removal modes were not explicit: ${JSON.stringify(titleRequests)}`)
  }
  await page.screenshot({ path: `${outDirectory}/library-removal-detail.png`, animations: 'disabled' })
  return {
    cancellation: true,
    detail: true,
    empty: true,
    individualFileModes: fileRequests,
    keyboard: true,
    partialFailure: true,
    place: { clear: clearPlace, remove: removePlace },
    retry: true,
    titleModes: titleRequests,
    viewport: viewportName,
  }
}

/** On a phone the Library's filters start folded behind one control. */
async function unfoldLibraryFilters(page) {
  if (viewportName === 'desktop') return
  const toggle = page.getByRole('button', { name: /^Filters/ })
  if (await toggle.getAttribute('aria-expanded') === 'false') await toggle.click()
}

async function cutoffFilter(page) {
  // Links may ask for both; choosing in the control asks for one or neither.
  await page.goto(`${stack.solarr}/library?missingOnly=true&cutoffUnmet=true&page=3`, {
    waitUntil: 'domcontentloaded',
  })
  await unfoldLibraryFilters(page)
  const both = page.getByRole('button', { name: /^Missing and below cutoff/ })
  await both.waitFor()
  const choose = async (current, option) => {
    await page.getByRole('button', { name: current }).focus()
    await page.keyboard.press('Enter')
    const choice = page.getByRole('option', { name: option, exact: true })
    await choice.focus()
    await page.keyboard.press('Enter')
  }
  await choose(/^Missing and below cutoff/, 'Below cutoff')
  await page.waitForURL((url) => {
    const pageNumber = url.searchParams.get('page')
    return url.searchParams.get('cutoffUnmet') === 'true' &&
      url.searchParams.get('missingOnly') === 'false' &&
      (pageNumber === null || pageNumber === '1')
  }, { timeout: 10_000 })
  await choose(/^Below cutoff/, 'Any files')
  await page.waitForURL((url) => url.searchParams.get('cutoffUnmet') === 'false', { timeout: 10_000 })
  await page.getByRole('button', { name: /^Any files/ }).waitFor()
  await page.goBack()
  await page.getByRole('button', { name: /^Below cutoff/ }).waitFor()
  await page.goBack()
  await both.waitFor()
  return { url: page.url() }
}

async function nativeTags(page) {
  await open(page, `${stack.solarr}/settings/tags`)
  const add = page.getByRole('button', { name: 'Add a tag' })
  await add.focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'New tag' })
  await dialog.getByRole('textbox', { name: 'Label' }).fill('Browser scope')
  const created = page.waitForResponse((response) =>
    response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/v1/tags',
  )
  await dialog.getByRole('button', { name: 'Save tag' }).click()
  const createResponse = await created
  if (!createResponse.ok()) throw new Error(`tag creation failed with ${createResponse.status()}`)
  const tag = await createResponse.json()

  await open(page, `${stack.solarr}/library/tv/bounded-series`)
  await page.getByRole('button', { name: 'Add tags' }).focus()
  await page.keyboard.press('Enter')
  const assignment = page.getByRole('checkbox', { name: 'Browser scope' })
  await assignment.focus()
  await page.keyboard.press('Space')
  const save = page.getByRole('button', { name: 'Save tags' })
  await page.keyboard.press('Tab')
  if (!await save.evaluate((node) => node === document.activeElement)) {
    throw new Error('Tab did not reach Save tags from the tag choices')
  }
  const assigned = page.waitForResponse((response) =>
    response.request().method() === 'PUT' &&
    new URL(response.url()).pathname.endsWith('/api/v1/library/tv/bounded-series/tags'),
  )
  await page.keyboard.press('Enter')
  const assignmentResponse = await assigned
  if (!assignmentResponse.ok()) throw new Error(`tag assignment failed with ${assignmentResponse.status()}`)

  const filteredRead = page.waitForResponse((response) => {
    const url = new URL(response.url())
    return url.pathname === '/api/v1/library' && url.searchParams.getAll('tag_id').includes(String(tag.id))
  })
  await page.goto(`${stack.solarr}/library?tagIds=${tag.id}&page=3`, { waitUntil: 'domcontentloaded' })
  await unfoldLibraryFilters(page)
  const filtered = await (await filteredRead).json()
  if (filtered.total !== 1 || filtered.items.length !== 1 || filtered.items[0].key !== 'bounded-series') {
    throw new Error(`tag filter did not return only its assigned target: ${JSON.stringify(filtered)}`)
  }
  const tagButton = page.getByRole('button', { name: /^Tags/ })
  await page.getByRole('button', { name: 'Tags: Browser scope' }).focus()
  await page.keyboard.press('Enter')
  const filter = page.getByRole('checkbox', { name: 'Browser scope' })
  await filter.waitFor()
  if (!await filter.isChecked()) throw new Error('tag filter URL state did not reach the control')
  await filter.focus()
  await page.keyboard.press('Space')
  await page.waitForURL((url) =>
    !tagIdsFrom(url).includes(tag.id) && url.searchParams.get('page') !== '3',
  )
  if (await filter.isChecked()) throw new Error('clear did not remove the selected tag filter')
  await page.goBack()
  await page.waitForURL((url) => tagIdsFrom(url).includes(tag.id))
  if (!await filter.isChecked()) throw new Error('Back did not restore the tag filter')
  await page.getByRole('button', { name: 'Clear tag filter' }).focus()
  await page.keyboard.press('Enter')
  await page.waitForURL((url) => !tagIdsFrom(url).includes(tag.id))
  await page.keyboard.press('Escape')
  await filter.waitFor({ state: 'hidden' })
  if (!await tagButton.evaluate((node) => node === document.activeElement)) {
    throw new Error('Escape did not return focus to the Tags button')
  }

  await open(page, `${stack.solarr}/settings/tags`)
  // Actions name the tag by its label alone; Delete is a row-menu item.
  await page.getByRole('button', { name: 'More actions for Browser scope', exact: true }).click()
  await page.getByRole('menuitem', { name: 'Delete' }).click()
  await page.getByRole('button', { name: 'Delete tag' }).click()
  const refusal = page.getByRole('alert')
  await refusal.waitFor()
  if (!/1 title/.test(await refusal.innerText())) {
    throw new Error(`referenced deletion did not explain the reference: ${await refusal.innerText()}`)
  }
  await page.screenshot({ path: `${outDirectory}/tags.png`, animations: 'disabled' })
  return { id: tag.id, keyboard: true, urlState: true, deletionRefused: true }
}

function tagIdsFrom(url) {
  const raw = url.searchParams.get('tagIds')
  if (raw === null) return []
  try {
    const decoded = JSON.parse(raw)
    return (Array.isArray(decoded) ? decoded : [decoded]).map(Number)
  } catch {
    return raw.split(',').map(Number)
  }
}

async function measureSearchAction(page) {
  await page.locator('main form:has(input[type="search"]) button[type="submit"]').waitFor()
  const bounds = await page.evaluate(() => {
    const form = document.querySelector('main form:has(input[type="search"])')
    const input = form?.querySelector('input[type="search"]')
    const button = form?.querySelector('button[type="submit"]')
    if (!input || !button) throw new Error('library search controls are missing')
    return {
      input: input.getBoundingClientRect().toJSON(),
      button: button.getBoundingClientRect().toJSON(),
    }
  })
  if (Math.abs(bounds.button.top - bounds.input.top) > 1 || bounds.button.left < bounds.input.right - 1 || bounds.button.right > viewport.width + 1) {
    throw new Error(`library search action overlaps its field: ${JSON.stringify(bounds)}`)
  }
  await page.locator('main form:has(input[type="search"]) input[type="search"]').focus()
  await page.keyboard.press('Tab')
  if (!await page.locator('main form:has(input[type="search"]) button[type="submit"]').evaluate((node) => node === document.activeElement)) {
    throw new Error('library search Tab did not reach Apply')
  }
  return { name: 'library search', ...bounds }
}

async function measureAlignedRow(page, name, rowSelector, count) {
  const measure = () => page.evaluate(({ rowSelector, count }) => {
    const row = document.querySelector(rowSelector)
    if (!row) throw new Error(`missing row ${rowSelector}`)
    const controls = [...row.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]), button:not([type="submit"])')]
      .filter((control) => control.getBoundingClientRect().width > 10)
      .slice(0, count)
    if (controls.length !== count) throw new Error(`found ${controls.length} controls in ${rowSelector}; expected ${count}`)
    return controls.map((control) => {
      const bounds = control.getBoundingClientRect()
      return { x: bounds.x, y: bounds.y, width: bounds.width, right: bounds.right, bottom: bounds.bottom }
    })
  }, { rowSelector, count })
  const original = await measure()
  const description = page.locator(`${rowSelector} [slot="description"]`).first()
  const originalHint = await description.textContent()
  await description.evaluate((node) => { node.textContent = `${node.textContent} `.repeat(12) })
  const wrapped = await measure()
  await description.evaluate((node, value) => { node.textContent = value }, originalHint)
  for (const [state, bounds] of [['original', original], ['wrapped', wrapped]]) {
    for (const control of bounds) {
      if (control.x < -1 || control.right > viewport.width + 1 || control.width < 160) {
        throw new Error(`${name}: ${state} control is clipped or cramped: ${JSON.stringify(bounds)}`)
      }
    }
    for (let index = 1; index < bounds.length; index += 1) {
      const previous = bounds[index - 1]
      const current = bounds[index]
      if (viewportName === 'desktop') {
        if (Math.abs(previous.y - current.y) > 2 || current.x < previous.right - 2) {
          throw new Error(`${name}: ${state} desktop controls do not share a row: ${JSON.stringify(bounds)}`)
        }
      } else if (current.y < previous.bottom - 1) {
        throw new Error(`${name}: ${state} phone controls overlap: ${JSON.stringify(bounds)}`)
      }
    }
  }
  const controls = page.locator(rowSelector).locator('input:not([type="hidden"]):not([type="checkbox"]):visible, button:not([type="submit"]):visible')
  await controls.first().focus()
  await page.keyboard.press('Tab')
  // A submit joined to its field comes next in tab order; step past it.
  if (await page.evaluate(() => document.activeElement?.matches('button[type="submit"]'))) {
    await page.keyboard.press('Tab')
  }
  if (!await controls.nth(1).evaluate((node) => node === document.activeElement)) {
    throw new Error(`${name}: keyboard tab did not reach the next control`)
  }
  return { name, original, wrapped }
}

async function notifierEvents(page) {
  const response = await fetch(`${stack.solarr}/api/v1/notifiers`, {
    method: 'POST',
    headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
    body: JSON.stringify({ key: 'events-test', name: 'Event choices', plugin_id: 'org.solarr.webhook', configuration: { url: 'http://127.0.0.1:1', surface: 'radarr', secret: 'fixture-only' } }),
  })
  if (!response.ok) throw new Error(`notifier seed failed: ${response.status}`)
  await open(page, `${stack.solarr}/settings/connect`)
  await page.getByRole('button', { name: 'Edit Event choices', exact: true }).click()
  const dialog = page.getByRole('dialog')
  const all = dialog.getByRole('checkbox', { name: 'All events, including future events' })
  const imported = dialog.getByRole('checkbox', { name: 'File imported or upgraded' })
  if (!await all.isChecked()) throw new Error('legacy notifier did not select all events')
  await all.focus()
  await page.keyboard.press('Space')
  await imported.focus()
  await page.keyboard.press('Space')
  const saved = page.waitForResponse((r) => r.url().endsWith('/api/v1/notifiers/events-test') && r.request().method() === 'PUT')
  await dialog.getByRole('button', { name: 'Save', exact: true }).click()
  const result = await saved
  if (!result.ok()) throw new Error(`notifier save failed: ${result.status()}`)
  const stored = await native('/notifiers/events-test')
  if (stored.notification_events?.length !== 0 || stored.configuration.secret !== '********') throw new Error('empty selection or retained credential failed')
  await page.reload()
  await page.getByRole('button', { name: 'Edit Event choices', exact: true }).click()
  if (await all.isChecked() || await imported.isChecked()) throw new Error('empty selection did not survive reload')
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)
  if (overflow) throw new Error('notifier editor overflows viewport')
  await dialog.getByText('File imported or upgraded', { exact: true }).evaluate((node) => node.scrollIntoView({ block: 'center' }))
  await page.screenshot({ path: `${outDirectory}/notifier-events.png`, animations: 'disabled' })
  return { selection: stored.notification_events, keyboard: true, credentialsMasked: true }
}

/** Admin-only controls appear for the Admin fixture and are absent for other roles. */
async function roleAccess(page) {
  const role = process.env.WEB_VERIFY_ROLE ?? 'admin'
  const admin = role === 'admin'
  const session = await page.evaluate(async () => (await fetch('/api/v1/session')).json())
  const expected = {
    admin: ['library.manage', 'library.read', 'settings.manage', 'users.manage'],
    editor: ['library.manage', 'library.read'],
    viewer: ['library.read'],
    requester: [],
  }[role]
  if (expected === undefined) throw new Error(`unknown role ${role}`)
  for (const permission of ['users.manage', 'settings.manage', 'library.manage', 'library.read']) {
    if (session.permissions.includes(permission) !== expected.includes(permission)) {
      throw new Error(`${role} session ${expected.includes(permission) ? 'lacks' : 'has'} ${permission}`)
    }
  }
  if (session.permissions.includes('requests.own') !== (role === 'requester')) {
    throw new Error(`${role} session holds ${session.permissions.join(', ')}`)
  }
  if (role === 'requester') {
    // The library's pages, settings among them, are not there for a Requester.
    for (const path of ['/settings', '/settings/tags', '/library']) {
      await open(page, `${stack.solarr}${path}`)
      await page.getByRole('heading', { level: 1, name: 'Not found', exact: true }).waitFor()
    }
    return { role, permissions: session.permissions, usersSection: false, addTag: false }
  }
  await open(page, `${stack.solarr}/settings`)
  const usersLink = page.getByRole('link', { name: /^Users / })
  await page.getByRole('heading', { level: 1 }).first().waitFor()
  if (await usersLink.count() !== (admin ? 1 : 0)) {
    throw new Error(`Settings ${admin ? 'omits' : 'offers'} the Users section for ${role}`)
  }
  await open(page, `${stack.solarr}/settings/tags`)
  const add = page.getByRole('button', { name: 'Add a tag' })
  await page.getByRole('heading', { level: 1 }).first().waitFor()
  if (await add.count() !== (admin ? 1 : 0)) {
    throw new Error(`Tags ${admin ? 'omits' : 'offers'} Add a tag for ${role}`)
  }
  return { role, permissions: session.permissions, usersSection: admin, addTag: admin }
}

/**
 * Failing providers of one kind share one System health row. The fresh
 * host has no providers, so the health read is answered with a fixture inside
 * the host's contract; the row, its keyboard disclosure and the page width are
 * the browser's own.
 */
async function healthGrouping(page) {
  const checked = '2026-10-11T10:00:00Z'
  const provider = (kind, key, component, status, message) => ({
    category: 'provider', checked_at: checked, component, duration_ms: 5,
    guidance: 'provider-unreachable', id: `${kind}:${key}`, key, kind, message,
    stale: false, status,
  })
  const names = [
    'Torrent Downloads (Prowlarr) with a long name that must wrap', 'Nyaa', 'Old tracker',
  ]
  const body = {
    checked_at: checked,
    checks: [
      provider('indexer', 'td', names[0], 'error', 'HTTP 502 from http://prowlarr:9696/12/api'),
      provider('indexer', 'nyaa', names[1], 'error', 'connection refused'),
      provider('indexer', 'old', names[2], 'warning', 'No answer within 10 seconds'),
      provider('download-client', 'sab', 'SABnzbd', 'error', 'connection refused'),
    ],
    run: null, running: false, stale_after_seconds: 43200,
  }
  await page.route('**/api/v1/diagnostics/health', (route) => route.fulfill({ json: body }))
  try {
    await open(page, `${stack.solarr}/system/status`)
    const problems = page.getByTestId('health-problems')
    await problems.getByText('3 indexers failing', { exact: true }).waitFor()
    if (await problems.getByText('SABnzbd', { exact: true }).count() !== 1) {
      throw new Error('the lone download-client failure lost its own row')
    }
    // The toggle names each member, worst first.
    const toggle = problems.getByRole('button', { name: `Details ${names.join(', ')}`, exact: true })
    if (await toggle.count() !== 1) throw new Error('the grouped row has no Details disclosure')
    await toggle.focus()
    await page.keyboard.press('Enter')
    if (await toggle.getAttribute('aria-expanded') !== 'true') {
      throw new Error('Enter did not open the grouped row')
    }
    for (const message of ['HTTP 502 from http://prowlarr:9696/12/api', 'No answer within 10 seconds']) {
      await problems.getByText(message, { exact: true }).waitFor()
    }
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )
    if (overflow > 0) throw new Error(`System status overflows by ${overflow}px when expanded`)
    const screenshot = `${outDirectory}/health-grouping-${viewportName}.png`
    await problems.screenshot({ path: screenshot })
    return { overflow, screenshot }
  } finally {
    await page.unroute('**/api/v1/diagnostics/health')
  }
}

/**
 * One loading language. With the host's reads held back, a client-side
 * navigation draws the top route bar and a skeleton shaped like the page
 * (posters, table rows, a title's header); a reload with the session held back
 * draws the logo splash. Reduced motion keeps the skeleton still and drops the
 * bar, and a read that answers at once draws no loader at all.
 */
/**
 * Where the route bar's sweep starts, left to right and right to left: frozen
 * at its first frame, the segment must sit at the reading start.
 */
async function sweepStart(page) {
  const sides = {}
  for (const dir of ['ltr', 'rtl']) {
    sides[dir] = await page.evaluate((direction) => {
      const track = document.querySelector('[data-route-progress] [data-indeterminate-bar]')
      const segment = track?.firstElementChild
      if (!(track instanceof HTMLElement) || !(segment instanceof HTMLElement)) return null
      document.documentElement.dir = direction
      const [sweep] = segment.getAnimations()
      if (sweep === undefined) return null
      sweep.pause()
      sweep.currentTime = 0
      const outer = track.getBoundingClientRect()
      const inner = segment.getBoundingClientRect()
      sweep.play()
      document.documentElement.dir = 'ltr'
      return (inner.left + inner.width / 2 - outer.left) / outer.width
    }, dir)
  }
  if (sides.ltr === null || sides.ltr >= 0.5) throw new Error(`LTR sweep starts at ${sides.ltr}`)
  if (sides.rtl === null || sides.rtl <= 0.5) throw new Error(`RTL sweep starts at ${sides.rtl}`)
  return sides
}

/**
 * Downloads, History and Blocklist are tabs of one Activity entry. The
 * sidebar (or the phone drawer) offers Activity alone and keeps it current on
 * each tab; the tabs switch by keyboard and return to the filters they were
 * left with; the old addresses still open; a title's page has its own History
 * panel. Nothing overflows.
 */
/**
 * A series' alternative titles are edited by keyboard and kept.
 *
 * On Bounded Series, a title tied to season 2 is added and saved by keyboard,
 * the host holds it and a reload shows it. A second series already binds that
 * title, so the editor names it under the row: a season pack named only by the
 * title is matched to neither. Removing the title saves an empty list; the
 * removed title is then listed and restored by keyboard. The opened
 * editor has no serious axe finding and does not overflow.
 */
async function seriesAliases(page) {
  const evidence = {}
  const arc = 'Bounded Series Second Arc'
  const notice = () =>
    page.getByText(/Also a title of Verify Alias Holder, so a season pack named only by this title is matched to none/)
  const holder = await fetch(`${stack.solarr}/api/v1/series`, {
    method: 'POST',
    headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      key: 'verify-alias-holder',
      title: 'Verify Alias Holder',
      aliases: [{ title: arc }],
      episodes: [{ key: 's01e01', season: 1, number: 1 }],
    }),
  })
  if (!holder.ok) throw new Error(`series seed failed: ${holder.status}`)
  const overflow = () =>
    page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  const openEditor = async () => {
    await open(page, `${stack.solarr}/library/tv/bounded-series`)
    await page.getByRole('button', { name: 'Details', exact: true }).first().focus()
    await page.keyboard.press('Enter')
    const disclosure = page.getByRole('button', { name: /Alternative titles/ })
    await disclosure.focus()
    await page.keyboard.press('Enter')
    if ((await disclosure.getAttribute('aria-expanded')) !== 'true') {
      throw new Error('Enter on Alternative titles did not open the editor')
    }
  }
  const focusedName = () =>
    page.evaluate(() => {
      const active = document.activeElement
      return active?.getAttribute('aria-label') ?? active?.labels?.[0]?.textContent ?? active?.textContent ?? null
    })

  await openEditor()
  await page.getByText('No alternative titles', { exact: true }).waitFor()
  await page.getByRole('button', { name: 'Add a title', exact: true }).focus()
  await page.keyboard.press('Enter')
  await page.getByRole('textbox', { name: 'Title', exact: true }).focus()
  await page.keyboard.type(arc)
  await page.keyboard.press('Tab')
  if ((await focusedName()) !== 'Season') {
    throw new Error(`Tab from the title reached ${await focusedName()}, not its season`)
  }
  await page.keyboard.type('2')
  // The season its releases state, next in the tab order.
  await page.keyboard.press('Tab')
  if ((await focusedName()) !== 'Release season') {
    throw new Error(`Tab from the season reached ${await focusedName()}, not its release season`)
  }
  await page.keyboard.type('1')
  const save = page.getByRole('button', { name: 'Save titles', exact: true })
  await save.focus()
  await page.keyboard.press('Enter')
  await notice().waitFor()
  // Saving re-seeds the rows in place, so focus stays on Save.
  if ((await focusedName()) !== 'Save titles') {
    throw new Error(`focus left Save after saving: ${await focusedName()}`)
  }
  const held = await native('/series/bounded-series/aliases')
  const expected = [{ title: arc, season: 2, scene_season: 1, shared_with: [{ key: 'verify-alias-holder', title: 'Verify Alias Holder', year: null }] }]
  if (JSON.stringify(held.aliases) !== JSON.stringify(expected)) {
    throw new Error(`the host holds ${JSON.stringify(held.aliases)}`)
  }
  const findings = await fatalFindings(page)
  if (findings.length > 0) throw new Error(`fatal accessibility findings: ${JSON.stringify(findings)}`)
  const spill = await overflow()
  if (spill > 0) throw new Error(`the opened editor overflows by ${spill}px`)
  evidence.saved = { held: held.aliases, overflow: spill }
  evidence.screenshot = `${outDirectory}/aliases-${viewportName}.png`
  await page.screenshot({ fullPage: true, path: evidence.screenshot })

  await openEditor()
  const title = page.getByRole('textbox', { name: 'Title', exact: true })
  const season = page.getByRole('textbox', { name: 'Season', exact: true })
  const releaseSeason = page.getByRole('textbox', { name: 'Release season', exact: true })
  const read = [await title.inputValue(), await season.inputValue(), await releaseSeason.inputValue()]
  if (JSON.stringify(read) !== JSON.stringify([arc, '2', '1'])) {
    throw new Error(`after reload the editor reads ${read.join(' / ')}`)
  }
  await notice().waitFor()

  await page.getByRole('button', { name: 'Remove alternative title 1', exact: true }).focus()
  await page.keyboard.press('Enter')
  if ((await focusedName()) !== 'Add a title') {
    throw new Error(`removing the only title left focus on ${await focusedName()}`)
  }
  await save.focus()
  await page.keyboard.press('Enter')
  await page.getByText('No alternative titles', { exact: true }).waitFor()
  // The empty list shows as soon as the row goes; the host holds it once saved.
  let cleared = await native('/series/bounded-series/aliases')
  for (const started = Date.now(); cleared.aliases.length !== 0 && Date.now() - started < 10_000; ) {
    await page.waitForTimeout(200)
    cleared = await native('/series/bounded-series/aliases')
  }
  if (cleared.aliases.length !== 0) throw new Error(`removal left ${JSON.stringify(cleared.aliases)}`)
  evidence.removed = true

  // The removed title is listed and comes back by keyboard, without retyping: its row
  // takes focus, and saving restores it on the host.
  const restore = page.getByRole('button', { name: `Restore ${arc}`, exact: true })
  await restore.waitFor()
  await restore.focus()
  await page.keyboard.press('Enter')
  if ((await focusedName()) !== 'Title' || (await title.inputValue()) !== arc) {
    throw new Error(`Restore left focus on ${await focusedName()} with ${await title.inputValue()}`)
  }
  if ((await page.getByRole('region', { name: 'Removed titles', exact: true }).count()) !== 0) {
    throw new Error('the restored title is still offered for restoring')
  }
  await save.focus()
  await page.keyboard.press('Enter')
  let restored = await native('/series/bounded-series/aliases')
  for (const started = Date.now(); restored.aliases.length === 0 && Date.now() - started < 10_000; ) {
    await page.waitForTimeout(200)
    restored = await native('/series/bounded-series/aliases')
  }
  if (restored.aliases[0]?.title !== arc || restored.removed.length !== 0) {
    throw new Error(`restoring left ${JSON.stringify(restored)}`)
  }
  const restoredFindings = await fatalFindings(page)
  if (restoredFindings.length > 0) {
    throw new Error(`fatal accessibility findings after restoring: ${JSON.stringify(restoredFindings)}`)
  }
  evidence.restored = { aliases: restored.aliases, removed: restored.removed }

  // Listed twice, the title stands for two seasons.
  const fill = async (name, index, text) => {
    await page.getByRole('textbox', { name, exact: true }).nth(index).focus()
    await page.keyboard.press('ControlOrMeta+a')
    await page.keyboard.type(text)
  }
  await fill('Season', 0, '2')
  await fill('Release season', 0, '1')
  await page.getByRole('button', { name: 'Add a title', exact: true }).focus()
  await page.keyboard.press('Enter')
  await fill('Title', 1, arc)
  await fill('Season', 1, '4')
  await fill('Release season', 1, '2')
  await save.focus()
  await page.keyboard.press('Enter')
  const both = [[arc, 2, 1], [arc, 4, 2]]
  let repeated = []
  for (const started = Date.now(); Date.now() - started < 10_000; ) {
    const now = await native('/series/bounded-series/aliases')
    repeated = now.aliases.map((alias) => [alias.title, alias.season, alias.scene_season])
    if (JSON.stringify(repeated) === JSON.stringify(both)) break
    await page.waitForTimeout(200)
  }
  if (JSON.stringify(repeated) !== JSON.stringify(both)) {
    throw new Error(`a repeated title left ${JSON.stringify(repeated)}`)
  }
  evidence.repeated = repeated
  await page.screenshot({ fullPage: true, path: `${outDirectory}/aliases-repeated-${viewportName}.png` })
  return evidence
}

/**
 * A search that fails at once still says so.
 *
 * The one indexer is a port nothing listens on, so the host finishes before or
 * around the page's next read. Pressed on a series' episode and on a movie,
 * the outcome shows, and a reload does not bring it back.
 */
async function searchOutcome(page) {
  const created = await fetch(`${stack.solarr}/api/v1/indexers`, {
    method: 'POST',
    headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: 'Verify Dead Indexer',
      plugin_id: 'org.solarr.torznab',
      configuration: { url: 'http://127.0.0.1:1', api_key: 'unused', timeout: '1' },
    }),
  })
  if (!created.ok) throw new Error(`indexer seed failed: ${created.status} ${await created.text()}`)
  const evidence = {}
  const outcome = () =>
    page.getByText(/^(Search failed|No matching download started)$/).filter({ visible: true }).first()
  const journeys = [
    { name: 'series', path: '/library/tv/bounded-series', target: 'tv/bounded-series' },
    { name: 'movie', path: '/library/movie/synthetic-00000', target: 'movie/synthetic-00000' },
  ]
  for (const { name, path, target } of journeys) {
    await open(page, `${stack.solarr}${path}`)
    if (name === 'series') {
      const choice = page.getByRole('checkbox', { name: 'Choose S01E01', exact: true })
      if ((await choice.count()) === 0) {
        await page.getByRole('button', { name: /^Season 1\b/ }).first().click()
      }
      await choice.focus()
      await page.keyboard.press('Space')
    }
    const search = page.getByRole('main').getByRole('button', { name: 'Search', exact: true }).first()
    await search.focus()
    await page.keyboard.press('Enter')
    await outcome().waitFor({ state: 'visible', timeout: 20_000 })
    const shown = (await outcome().innerText()).trim()
    const [latest] = await native(`/search-operations?limit=1&target=${encodeURIComponent(target)}`)
    const expected = { failed: 'Search failed', no_result: 'No matching download started' }[latest?.outcome]
    if (shown !== expected) {
      throw new Error(`${name} shows ${shown}, the host recorded ${JSON.stringify(latest)}`)
    }
    const screenshot = `${outDirectory}/search-outcome-${name}-${viewportName}.png`
    await page.screenshot({ fullPage: true, path: screenshot })
    await open(page, `${stack.solarr}${path}`)
    await page.waitForTimeout(1_500)
    if (await outcome().isVisible()) throw new Error(`${name} brought a finished search back after reload`)
    evidence[name] = { host: latest.outcome, ran: [latest.started, latest.ended], screenshot, shown }
  }
  return evidence
}

/**
 * A hand search answers in front of the reader, however far down the list.
 *
 * The releases are stubbed at the network, enough of them to scroll, and the
 * grab of the last one is refused: its reason has to be in view of its row.
 */
async function handSearch(page) {
  await open(page, `${stack.solarr}/library/tv/bounded-series`)
  const choices = page.getByRole('checkbox', { name: /^Choose S01E/ })
  if ((await choices.count()) === 0) {
    await page.getByRole('button', { name: /^Season 1\b/ }).first().click()
  }
  const candidates = Array.from({ length: 24 }, (_, index) => ({
    accepted: index === 0,
    acquisition: null,
    category: index === 0 ? null : 'quality',
    format_score: 24 - index,
    grabbable: true,
    id: `cand-${index}`,
    indexer: 'Verify Indexer',
    info_url: null,
    languages: ['english'],
    matched_formats: ['hevc', 'Repack'],
    protocol: 'torrent',
    published: '2026-10-11T12:00:00Z',
    quality: 'webdl-1080p',
    reason: 'verify reason',
    seeders: 10 + index,
    size: 1_500_000_000,
    title: `Bounded.Series.S01E24.1080p.WEB-DL.A.Release.With.A.Long.Name-GRP${index}`,
  }))
  const isReleases = (url) => url.pathname === '/api/v1/releases'
  const isGrab = (url) => url.pathname === '/api/v1/releases/grab'
  await page.route(isReleases, (route) => route.fulfill({ json: candidates }))
  await page.route(isGrab, (route) => {
    if (route.request().postDataJSON().candidate !== 'cand-0') {
      return route.fulfill({ json: { detail: 'verify refusal' }, status: 409 })
    }
    // The list is read again after a grab, and then says so itself.
    candidates[0].acquisition = 'verify-grab'
    return route.fulfill({
      json: {
        download_client: 'verify', id: 'verify-grab', items: ['x'], key: 'bounded-series',
        message: 'started', owner: 'tv', release: null, state: 'grabbed', target: 'tv/bounded-series',
      },
      status: 201,
    })
  })
  const inside = async (locator, what) => {
    const box = await locator.boundingBox()
    if (!box || box.x < 0 || box.y < 0 || box.x + box.width > viewport.width || box.y + box.height > viewport.height) {
      throw new Error(`${what} is outside the viewport: ${JSON.stringify(box)}`)
    }
    return box
  }
  try {
    const last = choices.last()
    await last.focus()
    await page.keyboard.press('Space')
    const start = page.getByRole('button', { name: 'Search by hand', exact: true })
    await start.focus()
    const scrolled = await page.evaluate(() => scrollY)
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog', { name: /^Search by hand for Bounded Series/ })
    const first = dialog.getByRole('button', { name: /^Grab / }).first()
    await first.waitFor()
    await page.waitForTimeout(400)
    const evidence = { dialog: await inside(dialog, 'the dialog'), first: await inside(first, 'the first Grab') }
    const screenshot = `${outDirectory}/hand-search-${viewportName}.png`
    await page.screenshot({ path: screenshot })
    await first.focus()
    await page.keyboard.press('Enter')
    const download = dialog.getByRole('link', { name: `Open in Downloads: ${candidates[0].title}`, exact: true })
    await download.waitFor()
    await page.waitForTimeout(200)
    if (!await download.evaluate((node) => node === document.activeElement)) {
      throw new Error(
        `a grab left focus on ${await page.evaluate(() => document.activeElement?.outerHTML.slice(0, 200))}`,
      )
    }
    const grab = dialog.getByRole('button', { name: /^Grab / }).last()
    await grab.focus()
    await page.keyboard.press('Enter')
    const alert = dialog.getByRole('alert')
    await alert.waitFor()
    evidence.refusal = await inside(alert, 'the refused grab')
    evidence.lastGrab = await inside(grab, 'the refused row')
    const refused = `${outDirectory}/hand-search-refused-${viewportName}.png`
    await page.screenshot({ path: refused })
    const wide = await dialog.evaluate((node) =>
      [node, ...node.querySelectorAll('*')].some(
        (one) => ['auto', 'scroll'].includes(getComputedStyle(one).overflowX) && one.scrollWidth > one.clientWidth + 1,
      ),
    )
    if (wide) throw new Error('the releases scroll sideways inside the dialog')
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    await page.waitForTimeout(200)
    if (!await start.evaluate((node) => node === document.activeElement)) {
      throw new Error('closing the hand search did not return focus to its button')
    }
    const after = await page.evaluate(() => scrollY)
    if (Math.abs(after - scrolled) > 2) throw new Error(`the page moved from ${scrolled} to ${after}`)
    return { ...evidence, refused, screenshot, scrolled }
  } finally {
    await page.unroute(isReleases)
    await page.unroute(isGrab)
  }
}

/**
 * Quality sizes, by pointer and by browser Back.
 *
 * SDTV is stored with a maximum and "prefer the largest", so the preference
 * waits on the maximum as a halo below its dot. A pointer on the visible ring
 * takes the preference and one on the dot takes the maximum, each moving only
 * its own value. Then an edit is saved while the host holds the answer back:
 * browser Back says it waits for the save, has no serious axe finding, and
 * leaves once the save lands.
 */
async function qualitySizes(page) {
  const evidence = {}
  const stored = await fetch(`${stack.solarr}/api/v1/quality-sizes`, {
    method: 'PUT',
    headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
    body: JSON.stringify([{ kind: 'tv', definition: 'sdtv', minimum: 2, maximum: 100, preferred: null }]),
  })
  if (!stored.ok) throw new Error(`quality size seed failed: ${stored.status}`)
  await open(page, `${stack.solarr}/settings`)
  await page.getByRole('main').getByRole('link', { name: /^Quality sizes/ }).first().click()
  await page.getByTestId('quality-sizes-tv').waitFor()
  const sdtv = page.getByTestId('quality-sizes-tv').locator('li').filter({ has: page.getByText('SDTV', { exact: true }) })
  const preferred = sdtv.getByRole('slider', { name: 'Preferred size for SDTV', exact: true })
  const maximum = sdtv.getByRole('slider', { name: 'Maximum for SDTV', exact: true })
  const texts = async () => ({
    preferred: await preferred.getAttribute('aria-valuetext'),
    maximum: await maximum.getAttribute('aria-valuetext'),
  })
  const thumbBox = async (input) => {
    const box = await input.locator('xpath=ancestor::*[contains(@class,"rounded-full")][1]').boundingBox()
    if (box === null) throw new Error('a thumb has no box')
    return box
  }
  /** What a pointer at (x, y) lands on: the slider input of the thumb there. */
  const hit = (x, y) =>
    page.evaluate(([px, py]) => document.elementFromPoint(px, py)?.closest('[class*="rounded-full"]')?.querySelector('input')?.getAttribute('aria-label') ?? null, [x, y])
  const drag = async (x, y, by) => {
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(x + by / 2, y, { steps: 4 })
    await page.mouse.move(x + by, y, { steps: 4 })
    await page.mouse.up()
  }
  const discard = async () => {
    await page.getByRole('button', { name: 'Discard changes', exact: true }).click()
    await page.getByTestId('quality-sizes-save').waitFor({ state: 'detached' })
  }

  const before = await texts()
  const halo = await thumbBox(preferred)
  const dot = await thumbBox(maximum)
  const centre = { x: dot.x + dot.width / 2, y: dot.y + dot.height / 2 }
  if (Math.abs(halo.x + halo.width / 2 - centre.x) > 1 || halo.width <= dot.width) {
    throw new Error(`the halo ${JSON.stringify(halo)} does not surround the dot ${JSON.stringify(dot)}`)
  }
  // The ring is drawn from 12px to 16px out; the dot's hit area ends at 12px.
  const ring = { x: centre.x - 14, y: centre.y }
  const onRing = await hit(ring.x, ring.y)
  const onDot = await hit(centre.x, centre.y)
  if (onRing !== 'Preferred size for' || onDot !== 'Maximum for') {
    throw new Error(`the ring takes ${onRing} and the dot ${onDot}`)
  }
  evidence.boxes = { halo, dot }
  await page.screenshot({ path: `${outDirectory}/quality-sizes-halo-${viewportName}.png`, clip: { x: centre.x - 120, y: centre.y - 40, width: 160, height: 80 } })

  await drag(ring.x, ring.y, -60)
  const ringMoved = await texts()
  if (ringMoved.preferred === before.preferred || ringMoved.maximum !== before.maximum) {
    throw new Error(`a drag on the ring changed ${JSON.stringify(before)} to ${JSON.stringify(ringMoved)}`)
  }
  await discard()
  await drag(centre.x, centre.y, -60)
  const dotMoved = await texts()
  if (dotMoved.maximum === before.maximum || dotMoved.preferred !== before.preferred) {
    throw new Error(`a drag on the dot changed ${JSON.stringify(before)} to ${JSON.stringify(dotMoved)}`)
  }
  evidence.pointer = { before, ringMoved, dotMoved }

  // Back with an edit held asks; Stay keeps the page and puts the address back.
  await page.goBack()
  const asked = page.getByRole('dialog', { name: 'Leave without saving 1 change?', exact: true })
  await asked.waitFor()
  await asked.getByRole('button', { name: 'Stay on this page', exact: true }).click()
  await asked.waitFor({ state: 'detached' })
  await page.waitForURL((url) => url.pathname === '/settings/quality-sizes', { timeout: 10_000 })

  // Browser Back while the save is out waits for it, and says so.
  let release = () => undefined
  const held = new Promise((resolve) => { release = resolve })
  await page.route('**/api/v1/quality-sizes', async (route) => {
    if (route.request().method() !== 'PUT') return route.fallback()
    await held
    return route.fallback()
  })
  try {
  await page.getByRole('button', { name: 'Save changes', exact: true }).click()
  await page.goBack()
  const waiting = page.getByRole('dialog', { name: 'Saving your changes', exact: true })
  await waiting.waitFor()
  // The browser has already moved its address when the router asks
  // (TanStack history awaits the blocker after popstate), so the page, not
  // the URL, shows that nothing left yet.
  if (!(await page.getByTestId('quality-sizes-tv').isVisible())) {
    throw new Error(`Back left the page during the save, for ${page.url()}`)
  }
  const findings = await fatalFindings(page)
  if (findings.length > 0) throw new Error(`fatal accessibility findings while waiting: ${JSON.stringify(findings)}`)
  release()
  await page.getByTestId('quality-sizes-tv').waitFor({ state: 'detached', timeout: 10_000 })
  if (new URL(page.url()).pathname !== '/settings') throw new Error(`the save let Back through to ${page.url()}`)
  } finally {
    release()
    await page.unroute('**/api/v1/quality-sizes')
  }
  const saved = (await native('/quality-sizes')).find((entry) => entry.kind === 'tv' && entry.definition === 'sdtv')
  if (saved?.maximum === 100) throw new Error(`the save did not land: ${JSON.stringify(saved)}`)
  evidence.back = { saved }

  // A minimum just below a "prefer the largest" maximum stays above the halo.
  // The track's width differs by viewport, so the minimum is chosen to put
  // its visible dot on a point inside the halo's ring (14px out, past the
  // maximum's 12px hit area).
  let low = null
  let top = null
  let point = null
  for (const minimum of [80, 83, 86, 88, 90, 92, 94]) {
    const narrow = await fetch(`${stack.solarr}/api/v1/quality-sizes`, {
      method: 'PUT',
      headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
      body: JSON.stringify([{ kind: 'tv', definition: 'sdtv', minimum, maximum: 100, preferred: null }]),
    })
    if (!narrow.ok) throw new Error(`narrow seed failed: ${narrow.status}`)
    await open(page, `${stack.solarr}/settings/quality-sizes`)
    low = await thumbBox(sdtv.getByRole('slider', { name: 'Minimum for SDTV', exact: true }))
    top = await thumbBox(maximum)
    point = { x: top.x + top.width / 2 - 14, y: low.y + low.height / 2 }
    if (Math.abs(point.x - (low.x + low.width / 2)) <= 6) break
    point = null
  }
  if (point === null) throw new Error(`no seeded minimum put its dot under the halo: ${JSON.stringify({ low, top })}`)
  const onLow = await hit(point.x, point.y)
  if (onLow !== 'Minimum for') throw new Error(`the minimum's dot beside the halo takes ${onLow}`)
  evidence.narrow = { low, top, onLow }
  return evidence
}

/**
 * Controls that keep focus while their write is out.
 *
 * - Preferences' Start page Select, its save held back by the browser, keeps
 *   focus as a pending trigger that does not open until the save lands.
 * - Parse's mode RadioGroup, its reading held back, is read-only: an arrow
 *   moves focus to the other option without choosing it.
 * - Media management's Save naming, once its save has landed and nothing is
 *   left to save, keeps focus held (`aria-disabled`, `data-held`) and is
 *   really disabled once focus leaves it. Whether another tab in front keeps
 *   the hold is recorded only: headless Chromium keeps `document.hasFocus()`.
 * No step has a serious axe finding. The Start page and naming are put back.
 */
async function heldControls(page) {
  const evidence = {}
  const active = () =>
    page.evaluate(() => {
      const element = document.activeElement
      return {
        name: element?.getAttribute('aria-label') ?? element?.textContent?.trim() ?? null,
        role: element?.getAttribute('role') ?? element?.tagName.toLowerCase() ?? null,
        ariaDisabled: element?.getAttribute('aria-disabled') ?? null,
        disabled: element instanceof HTMLButtonElement ? element.disabled : null,
        checked: element?.getAttribute('aria-checked') ?? (element instanceof HTMLInputElement ? String(element.checked) : null),
        pending: element?.hasAttribute('data-pending') ?? false,
      }
    })
  const noFindings = async (where) => {
    const findings = await fatalFindings(page)
    if (findings.length > 0) throw new Error(`fatal accessibility findings ${where}: ${JSON.stringify(findings)}`)
  }
  const routes = []
  /** Hold the matching requests back until the returned release is called. */
  const hold = async (pattern, method) => {
    let release = () => undefined
    const held = new Promise((resolve) => { release = resolve })
    const handler = async (route) => {
      if (route.request().method() !== method) return route.fallback()
      await held
      return route.fallback()
    }
    await page.route(pattern, handler)
    // Released, the route passes requests on; it is removed once the check
    // ends, since unrouting while the held request is in flight waits on it.
    routes.push([pattern, handler])
    return async () => release()
  }
  try {

  // A pending Select keeps focus and does not open.
  await open(page, `${stack.solarr}/preferences`)
  const startPage = page.getByRole('button', { name: /Start page/ }).first()
  let release = await hold('**/api/v1/session/preferences', 'PATCH')
  try {
    await startPage.focus()
    await page.keyboard.press('Enter')
    const listbox = page.getByRole('listbox')
    await listbox.waitFor()
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('Enter')
    await listbox.waitFor({ state: 'detached' })
    await page.waitForFunction(() => document.activeElement?.hasAttribute('data-pending') ?? false, null, { timeout: 5_000 })
    const pendingSelect = await active()
    await page.keyboard.press('Enter')
    // An absence: a short wait for an open that should not come.
    await page.waitForTimeout(300)
    if ((await page.getByRole('listbox').count()) !== 0 || (await startPage.getAttribute('aria-expanded')) === 'true') {
      throw new Error('a pending Select opened')
    }
    await noFindings('on a pending Select')
    evidence.select = pendingSelect
  } finally {
    await release()
  }
  await page.getByText('Preferences saved.', { exact: true }).waitFor()
  if (!(await startPage.evaluate((element) => element === document.activeElement))) {
    throw new Error(`the Select lost focus once saved: ${JSON.stringify(await active())}`)
  }

  // A read-only RadioGroup moves focus but keeps the choice.
  await open(page, `${stack.solarr}/system/parse`)
  release = await hold('**/api/v1/resolve*', 'POST')
  try {
    await page.getByRole('textbox', { name: 'Release title', exact: true }).fill('Bounded.Series.S01E04.1080p.WEB-DL')
    await page.keyboard.press('Enter')
    await page.getByRole('button', { name: /Reading/ }).waitFor()
    const titleMode = page.getByRole('radio', { name: 'A release title', exact: true })
    const pathMode = page.getByRole('radio', { name: 'A file path', exact: true })
    await titleMode.focus()
    await page.keyboard.press('ArrowRight')
    const moved = await active()
    if (!(await pathMode.evaluate((element) => element === document.activeElement))) {
      throw new Error(`ArrowRight in a pending group left focus on ${JSON.stringify(moved)}`)
    }
    if (!(await titleMode.isChecked()) || (await pathMode.isChecked())) {
      throw new Error('an arrow in a pending group changed the choice')
    }
    await noFindings('on a read-only RadioGroup')
    evidence.radio = moved
  } finally {
    await release()
  }

  // A Save with nothing left to save stays focused, held, until focus leaves.
  await open(page, `${stack.solarr}/settings/media-management`)
  const movieFile = page.getByRole('textbox', { name: 'Movie file', exact: true })
  const form = page.locator('form').filter({ has: movieFile })
  const save = form.getByRole('button', { name: 'Save naming', exact: true })
  const original = await movieFile.inputValue()
  await movieFile.fill(`${original} - Verify`)
  await page.waitForFunction((element) => !element.hasAttribute('disabled') && element.getAttribute('aria-disabled') !== 'true', await save.elementHandle(), { timeout: 10_000 })
  await save.focus()
  const saved = page.waitForResponse((response) => response.request().method() === 'PUT' && response.url().includes('/api/v1/naming/'))
  await page.keyboard.press('Enter')
  if (!(await saved).ok()) throw new Error('the naming save failed')
  // Held, not pending: disabled because nothing is left, and focused.
  await page.waitForFunction((element) => element.hasAttribute('data-held'), await save.elementHandle(), { timeout: 10_000 })
  const held = await active()
  if (held.name !== 'Save naming' || held.disabled) throw new Error(`Save after saving is ${JSON.stringify(held)}`)
  await noFindings('on a held Save')
  // The window in the background blurs it towards nothing; the hold stays.
  const other = await page.context().newPage()
  await other.bringToFront()
  const backgrounded = await page.evaluate(() => document.hasFocus())
  await page.bringToFront()
  await other.close()
  const returned = await active()
  if (returned.name !== 'Save naming' || returned.ariaDisabled !== 'true') {
    throw new Error(`after the window came back, focus is ${JSON.stringify(returned)}`)
  }
  await page.keyboard.press('Shift+Tab')
  if (!(await save.isDisabled())) throw new Error('Save is not disabled once focus left it')
  await movieFile.fill(original)
  const restore = form.getByRole('button', { name: 'Save naming', exact: true })
  await page.waitForFunction((element) => !element.hasAttribute('disabled'), await restore.elementHandle(), { timeout: 10_000 })
  const restored = page.waitForResponse((response) => response.request().method() === 'PUT' && response.url().includes('/api/v1/naming/'))
  await restore.click()
  if (!(await restored).ok()) throw new Error('putting the naming back failed')
  evidence.button = { held, backgrounded, returned }
  return evidence
  } finally {
    for (const [pattern, handler] of routes) await page.unroute(pattern, handler)
    await page.evaluate(() => fetch('/api/v1/session/preferences', {
      body: JSON.stringify({ shell: { start_page: null } }),
      headers: { 'Content-Type': 'application/json' },
      method: 'PATCH',
    }))
  }
}

/**
 * Settings' groups in the sidebar, by keyboard alone.
 *
 * On a section page the group list follows the Settings entry in Tab order,
 * in setup order, with the page's group current. Enter on another group opens
 * its first section, which that group then holds as current. On a phone the
 * same list is reached through the Sections drawer, opened by keyboard. No
 * step has a serious axe finding.
 */
async function settingsKeyboard(page) {
  const evidence = {}
  const order = ['Media', 'Acquisition', 'Quality', 'Household', 'Integrations', 'General']
  const focused = () =>
    page.evaluate(() => ({
      text: document.activeElement?.textContent?.trim() ?? null,
      current: document.activeElement?.getAttribute('aria-current') ?? null,
      inGroups: document.activeElement?.closest('[aria-label="Settings groups"]') !== null,
    }))
  /** Tab until focus is on a group link, at most `limit` presses. */
  const tabToGroups = async (limit) => {
    for (let press = 0; press < limit; press += 1) {
      await page.keyboard.press('Tab')
      if ((await focused()).inGroups) return
    }
    throw new Error(`${limit} Tab presses never reached the settings groups`)
  }
  await open(page, `${stack.solarr}/settings/profiles`)
  if (viewportName !== 'desktop') {
    const menu = page.getByRole('button', { name: 'Sections', exact: true })
    await menu.focus()
    await page.keyboard.press('Enter')
    await page.getByRole('dialog', { name: 'Sections' }).waitFor()
  } else {
    await page.locator('body').focus()
  }
  await tabToGroups(40)
  const seen = [await focused()]
  for (let index = 1; index < order.length; index += 1) {
    await page.keyboard.press('Tab')
    seen.push(await focused())
  }
  if (JSON.stringify(seen.map((entry) => entry.text)) !== JSON.stringify(order) || !seen.every((entry) => entry.inGroups)) {
    throw new Error(`Tab through the groups reached ${JSON.stringify(seen)}`)
  }
  const current = seen.filter((entry) => entry.current === 'page').map((entry) => entry.text)
  if (JSON.stringify(current) !== JSON.stringify(['Quality'])) {
    throw new Error(`on Quality profiles the current group is ${JSON.stringify(current)}`)
  }
  const findings = await fatalFindings(page)
  if (findings.length > 0) throw new Error(`fatal accessibility findings in the groups: ${JSON.stringify(findings)}`)
  evidence.order = seen

  // Shift+Tab back to Integrations and open it by Enter.
  await page.keyboard.press('Shift+Tab')
  const integrations = await focused()
  if (integrations.text !== 'Integrations') throw new Error(`Shift+Tab reached ${JSON.stringify(integrations)}`)
  await page.keyboard.press('Enter')
  await page.waitForURL((url) => !url.pathname.startsWith('/settings/profiles'), { timeout: 10_000 })
  const opened = new URL(page.url()).pathname
  const groups = page.getByRole('list', { name: 'Settings groups', exact: true })
  if (viewportName !== 'desktop') {
    await page.getByRole('dialog', { name: 'Sections' }).waitFor({ state: 'detached' })
    await page.getByRole('button', { name: 'Sections', exact: true }).click()
  }
  const now = await groups.getByRole('link', { name: 'Integrations', exact: true }).getAttribute('aria-current')
  if (opened !== '/settings/media-servers' || now !== 'page') {
    throw new Error(`Enter on Integrations opened ${opened} with its group current ${now}`)
  }
  evidence.opened = opened
  return evidence
}

/**
 * A name field refuses a name the host would, as the host compares names:
 * composition, padding and case aside, `ß` folding to `ss`.
 *
 * A format called "Verify Größe" is stored; a new one typed " VERIFY GRÖSSE "
 * is refused at its Name field in this browser's own Unicode, before any
 * write, and the host refuses the same name too.
 */
async function nameRefusal(page) {
  const evidence = {}
  const post = (name) =>
    fetch(`${stack.solarr}/api/v1/custom-formats`, {
      method: 'POST',
      headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name,
        specifications: [
          { kind: 'subtitle-language', parameters: { language: 'english', others_only: 'true' } },
        ],
      }),
    })
  const stored = await post('Verify Größe')
  if (!stored.ok) throw new Error(`format seed failed: ${stored.status} ${await stored.text()}`)
  const seeded = await stored.json()
  const writes = []
  const listener = (request) => {
    if (request.method() === 'POST' && request.url().includes('/api/v1/custom-formats')) writes.push(request.url())
  }
  page.on('request', listener)
  try {
  await open(page, `${stack.solarr}/settings/formats`)
  await page.getByRole('button', { name: 'Add a custom format', exact: true }).click()
  const editor = page.getByTestId('format-editor')
  const name = editor.getByRole('textbox', { name: 'Name', exact: true })
  await name.fill(' VERIFY GRÖSSE ')
  await editor.getByRole('button', { name: 'Save the format', exact: true }).click()
  await page.waitForFunction((element) => element.getAttribute('aria-invalid') === 'true', await name.elementHandle(), { timeout: 5_000 })
  const said = await name.evaluate((element) =>
    (element.getAttribute('aria-describedby') ?? '')
      .split(' ')
      .map((id) => document.getElementById(id)?.textContent ?? '')
      .join(' '),
  )
  if (!said.includes('Another format is already called VERIFY GRÖSSE.')) {
    throw new Error(`the Name field says ${JSON.stringify(said)}`)
  }
  if (!(await name.evaluate((element) => element === document.activeElement))) {
    throw new Error('the refused Name field does not have focus')
  }
  if (writes.length !== 0) throw new Error(`a refused name was sent: ${JSON.stringify(writes)}`)
  const findings = await fatalFindings(page)
  if (findings.length > 0) throw new Error(`fatal accessibility findings on the refusal: ${JSON.stringify(findings)}`)
  const host = await post(' VERIFY GRÖSSE ')
  if (host.status !== 422) throw new Error(`the host answered ${host.status} for the same name`)
  evidence.refusal = { said, host: host.status }
  return evidence
  } finally {
    page.off('request', listener)
    await fetch(`${stack.solarr}/api/v1/custom-formats/${encodeURIComponent(seeded.key)}`, {
      method: 'DELETE',
      headers: { 'X-Api-Key': stack.solarrKey },
    })
  }
}

async function activityTabs(page) {
  const evidence = {}
  const sections = async () => {
    if (viewportName === 'desktop') return page.getByRole('navigation', { name: 'Sections', exact: true })
    await page.getByRole('button', { name: 'Sections', exact: true }).click()
    return page.getByRole('dialog', { name: 'Sections' }).getByRole('navigation', { name: 'Sections', exact: true })
  }
  const overflow = () =>
    page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)

  for (const [route, heading] of [['/queue', 'Downloads'], ['/history', 'History'], ['/blocklist', 'Blocklist']]) {
    await open(page, `${stack.solarr}${route}`)
    await page.getByRole('heading', { level: 1, name: heading, exact: true }).waitFor()
    const nav = await sections()
    for (const name of ['Downloads', 'History', 'Blocklist']) {
      if (await nav.getByRole('link', { name, exact: true }).count() !== 0) {
        throw new Error(`the sidebar still offers ${name} on ${route}`)
      }
    }
    const activity = nav.getByRole('link', { name: 'Activity', exact: true })
    if (await activity.getAttribute('aria-current') !== 'page') {
      throw new Error(`Activity is not the current section on ${route}`)
    }
    if (viewportName !== 'desktop') await page.keyboard.press('Escape')
    const tabs = page.getByRole('navigation', { name: 'Activity sections', exact: true })
    if (await tabs.getByRole('link', { name: heading, exact: true }).getAttribute('aria-current') !== 'page') {
      throw new Error(`the ${heading} tab is not current on ${route}`)
    }
    const spill = await overflow()
    if (spill > 0) throw new Error(`${route} overflows by ${spill}px`)
    evidence[route] = { overflow: spill }
  }

  // Keyboard: leave a filtered History by its Downloads tab, come back by its
  // History tab, and find the filter as it was left. Only the first tab is
  // focused by hand; after each switch focus must still be on the tab that was
  // chosen, so the next one is reached with Tab alone.
  await open(page, `${stack.solarr}/history?state=failed`)
  const tabs = page.getByRole('navigation', { name: 'Activity sections', exact: true })
  const focusedTab = () =>
    page.evaluate(() => {
      const active = document.activeElement
      return active?.closest('nav[aria-label="Activity sections"]') ? active.textContent : null
    })
  await tabs.getByRole('link', { name: 'Downloads', exact: true }).focus()
  await page.keyboard.press('Enter')
  await page.waitForURL((url) => url.pathname === '/queue')
  if (await focusedTab() !== 'Downloads') {
    throw new Error(`focus left the Downloads tab after switching: ${await focusedTab()}`)
  }
  await page.keyboard.press('Tab')
  if (await focusedTab() !== 'History') throw new Error('Tab from Downloads did not reach History')
  await page.keyboard.press('Enter')
  await page.waitForURL((url) => url.pathname === '/history')
  if (await focusedTab() !== 'History') {
    throw new Error(`focus left the History tab after switching: ${await focusedTab()}`)
  }
  const back = new URL(page.url())
  if (back.searchParams.get('state') !== 'failed') {
    throw new Error(`History lost its filter on the way back: ${back.search}`)
  }
  evidence.keyboard = { returnedTo: `${back.pathname}${back.search}` }
  evidence.tabs = `${outDirectory}/activity-tabs-${viewportName}.png`
  await page.screenshot({ path: evidence.tabs })

  // A title's own history, on its page.
  await open(page, `${stack.solarr}/library/tv/bounded-series`)
  // Folded until asked for: a title's history is heavy to read.
  const panel = page.getByTestId('target-history')
  await panel.getByRole('button', { name: /^History/ }).press('Enter')
  await panel.getByText('Nothing has happened to this title yet.', { exact: true }).waitFor()
  const spill = await overflow()
  if (spill > 0) throw new Error(`the title page overflows by ${spill}px`)
  evidence.titleHistory = `${outDirectory}/activity-title-history-${viewportName}.png`
  await panel.screenshot({ path: evidence.titleHistory })
  return evidence
}

async function loadingLanguage(page) {
  const evidence = {}
  const shot = (name) => `${outDirectory}/loading-${name}-${viewportName}.png`
  const go = (route) =>
    page.evaluate((href) => {
      window.history.pushState({}, '', href)
      window.dispatchEvent(new PopStateEvent('popstate'))
    }, route)
  const held = new Set()
  const hold = (pattern, ms) =>
    page.route(pattern, async (route) => {
      const pending = new Promise((resume) => setTimeout(resume, ms)).then(() => route.continue())
      held.add(pending)
      await pending.catch(() => undefined).finally(() => held.delete(pending))
    })
  const drain = async () => {
    while (held.size > 0) await Promise.all(held)
  }
  const pageReads = '**/api/v1/**'

  await open(page, `${stack.solarr}/settings`)
  await hold(pageReads, 2500)
  try {
    for (const [name, route, shape] of [
      ['posters', '/library', 'posters'],
      ['rows', '/queue', 'rows'],
      ['header', '/library/tv/bounded-series', 'header'],
    ]) {
      await go(route)
      await page.locator(`[data-skeleton="${shape}"]`).first().waitFor({ timeout: 2000 })
      const bar = page.locator('[data-route-progress] [data-indeterminate-bar]')
      if (!(await bar.isVisible())) throw new Error(`${route} drew no route progress bar`)
      const status = await page.locator(`[data-skeleton="${shape}"]`).first().getAttribute('role')
      if (status !== 'status') throw new Error(`${route} skeleton is not an announced status`)
      const box = await page.locator('[data-route-progress]').boundingBox()
      if (box === null || box.y > 0.5 || box.height > 4) {
        throw new Error(`route bar is not a thin bar on the top edge: ${JSON.stringify(box)}`)
      }
      await page.screenshot({ path: shot(name) })
      evidence[name] = { route, screenshot: shot(name), bar: box }
      if (name === 'posters') evidence.sweep = await sweepStart(page)
      await drain()
    }

    await page.emulateMedia({ reducedMotion: 'reduce' })
    await go('/settings')
    await drain()
    // A page not read yet, so its read is a first one.
    await go('/history')
    const still = page.locator('[data-skeleton="rows"]')
    await still.waitFor({ timeout: 2000 })
    await page.waitForTimeout(300)
    const animated = await still.evaluate((node) =>
      [...node.querySelectorAll('*')].filter((child) => getComputedStyle(child).animationName !== 'none').length,
    )
    if (animated > 0) throw new Error(`${animated} skeleton parts still animate under reduced motion`)
    if (await page.locator('[data-route-progress]').count() > 0) {
      throw new Error('route bar drawn under reduced motion')
    }
    await page.screenshot({ path: shot('reduced-motion') })
    evidence.reducedMotion = { animated, screenshot: shot('reduced-motion') }
    await drain()
  } finally {
    await page.unroute(pageReads)
    await page.emulateMedia({ reducedMotion: null })
  }

  // Answered at once: nothing may flash. Watch every mutation for a loader.
  await go('/settings')
  await page.getByRole('heading', { level: 1 }).first().waitFor()
  // Settle first: the route bar lingers briefly after the last read.
  await page.waitForFunction(
    () => !document.querySelector('[data-skeleton], [data-route-progress], [data-pending-shown]'),
  )
  await page.evaluate(() => {
    window.__loaderSeen = false
    window.__loaderWatch = new MutationObserver(() => {
      if (document.querySelector('[data-skeleton], [data-route-progress], [data-pending-shown]')) {
        window.__loaderSeen = true
      }
    })
    window.__loaderWatch.observe(document.body, { attributes: true, childList: true, subtree: true })
  })
  // A page not read yet, answered by the local host at once.
  const started = Date.now()
  const answered = page.waitForResponse((response) =>
    new URL(response.url()).pathname === '/api/v1/blocklist',
  )
  await go('/blocklist')
  await answered
  const answeredMs = Date.now() - started
  await page.waitForTimeout(400)
  const flashed = await page.evaluate(() => {
    window.__loaderWatch.disconnect()
    return window.__loaderSeen
  })
  if (flashed && answeredMs < 200) throw new Error(`a read answered in ${answeredMs}ms flashed a loader`)
  evidence.fastRead = { answeredMs, flashed }

  // The splash: a fresh load whose session read is held back.
  await hold('**/api/v1/session', 2500)
  try {
    await page.reload({ waitUntil: 'commit' })
    const splash = page.locator('[data-session-splash]')
    await splash.waitFor({ timeout: 2000 })
    if (!(await splash.locator('[data-mark]').isVisible())) throw new Error('splash has no mark')
    if (await splash.getAttribute('role') !== 'status') throw new Error('splash is not an announced status')
    await page.screenshot({ path: shot('splash') })
    evidence.splash = { screenshot: shot('splash'), text: await splash.innerText() }
    await drain()
  } finally {
    await page.unroute('**/api/v1/session')
  }
  await page.getByRole('heading', { level: 1 }).first().waitFor()
  return evidence
}

/**
 * Background activity in the top bar and as toasts. The activity read
 * is stubbed at the network (the synthetic host has no indexer or client to
 * produce events): the first answer is history and must not toast; the next
 * brings a batch of grabs and a failure. The indicator then opens its list by
 * keyboard and closes back to its trigger, with no horizontal overflow.
 */
async function backgroundActivity(page) {
  const evidence = {}
  const shot = (name) => `${outDirectory}/activity-${name}-${viewportName}.png`
  const overflow = () =>
    page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  const at = new Date().toISOString()
  const event = (id, kind, items, extra = {}) => ({
    acquisition: kind === 'searching' ? null : id,
    at,
    id,
    item_summary: items.join(', '),
    items,
    key: 'bounded-series',
    kind,
    message: '',
    owner: 'tv',
    title: 'Bounded Series',
    ...extra,
  })
  // What is in progress comes from the reads Wanted and Downloads use.
  const searching = [{
    acquisition: null,
    cancel_requested: false,
    category: '',
    created: '2026-10-11T12:00:00Z',
    deadline: '2026-10-11T12:05:00Z',
    ended: null,
    id: 'search-1',
    item_labels: ['S01E04'],
    item_summary: 'S01E04',
    items: ['s01e04'],
    key: 'bounded-series',
    late_acquisition: null,
    message: '',
    outcome: 'pending',
    owner: 'tv',
    phase: 'searching',
    reused: false,
    started: '2026-10-11T12:00:01Z',
    state: 'running',
    target: 'tv/bounded-series',
    title: 'Bounded Series',
  }]
  const activeSearches = (url) =>
    url.pathname === '/api/v1/search-operations' && !url.searchParams.has('target')
  const grabbedQueue = (url) =>
    url.pathname === '/api/v1/queue' && url.searchParams.getAll('state').join() === 'grabbed'
  await page.route(activeSearches, (route) =>
    route.fulfill({ contentType: 'application/json', body: JSON.stringify(searching) }))
  await page.route(grabbedQueue, (route) =>
    route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({ items: [], page: 1, page_size: 10, pages: 0, total: 0 }),
    }))
  const answers = [
    { cursor: '1.0', events: [event('old', 'imported', ['S01E01'])], more: false },
    {
      cursor: '5.0',
      events: [
        event('g1', 'grabbed', ['S01E02']),
        event('g2', 'grabbed', ['S01E03']),
        event('g3', 'grabbed', ['S01E05']),
        event('f1', 'failed', ['S01E06'], { message: 'the download client reported an error' }),
      ],
      more: false,
    },
  ]
  const asked = []
  await page.route('**/api/v1/activity**', (route) => {
    asked.push(new URL(route.request().url()).searchParams.get('since'))
    const body = answers.shift() ?? { cursor: '5.0', events: [], more: false }
    return route.fulfill({ contentType: 'application/json', body: JSON.stringify(body) })
  })
  try {
    await open(page, `${stack.solarr}/library`)
    const trigger = page.getByRole('button', { name: 'Activity, 1 in progress', exact: true })
    await trigger.waitFor()
    await page.waitForTimeout(2000)
    if (await page.getByRole('status').filter({ hasText: 'Bounded Series' }).count() !== 0) {
      throw new Error('history from before the page loaded was toasted')
    }

    // The tab becoming visible asks the read again, from the cursor.
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    const batch = page.getByRole('status').filter({ hasText: '3 releases grabbed for Bounded Series' })
    const failure = page.getByRole('status').filter({ hasText: 'Download failed: Bounded Series S01E06' })
    await batch.waitFor()
    await failure.waitFor()
    if (asked[1] !== '1.0') throw new Error(`the second read did not resume from the cursor: ${asked}`)
    evidence.toastOverflow = await overflow()
    if (evidence.toastOverflow > 0) throw new Error(`toasts overflow by ${evidence.toastOverflow}px`)
    evidence.toasts = shot('toasts')
    await page.screenshot({ path: evidence.toasts, animations: 'disabled' })

    // The routine batch passes; the failure stays.
    await batch.waitFor({ state: 'detached', timeout: 15_000 })
    if (await failure.count() !== 1) throw new Error('the failure toast did not stay')

    await trigger.focus()
    await page.keyboard.press('Enter')
    const panel = page.getByRole('dialog', { name: 'Activity', exact: true })
    await panel.waitFor()
    await panel.getByRole('link', { name: 'Bounded Series S01E04', exact: true }).waitFor()
    // Only what is in progress: past grabs and failures are Downloads' and History's.
    const rows = await panel.getByRole('listitem').count()
    if (rows !== 1) throw new Error(`the in-progress list shows ${rows} rows`)
    const box = await panel.boundingBox()
    if (box === null || box.x < 0 || box.x + box.width > viewport.width) {
      throw new Error(`the activity panel leaves the viewport: ${JSON.stringify(box)}`)
    }
    evidence.panelOverflow = await overflow()
    if (evidence.panelOverflow > 0) throw new Error(`the panel overflows by ${evidence.panelOverflow}px`)
    evidence.panel = shot('panel')
    await page.screenshot({ path: evidence.panel, animations: 'disabled' })
    await page.keyboard.press('Tab')
    const focused = await page.evaluate(() => document.activeElement?.textContent)
    if (focused !== 'Bounded Series S01E04') throw new Error(`Tab reached ${focused}`)
    await page.keyboard.press('Escape')
    await panel.waitFor({ state: 'detached' })
    const back = await page.evaluate(() => document.activeElement?.getAttribute('aria-label'))
    if (back !== 'Activity, 1 in progress') throw new Error(`focus returned to ${back}`)

    // Pressing the trigger again closes the panel rather than reopening it.
    await trigger.click()
    await panel.waitFor()
    await trigger.click()
    await panel.waitFor({ state: 'detached' })
    await page.waitForTimeout(300)
    if (await panel.count() !== 0) throw new Error('a second press reopened the activity panel')
    evidence.reads = asked
    evidence.inProgressRows = rows
    return evidence
  } finally {
    await page.unroute('**/api/v1/activity**')
    await page.unroute(activeSearches)
    await page.unroute(grabbedQueue)
  }
}

/**
 * Pages (ADR-0068) remember what was last chosen on them. Switching
 * the Library layout and the calendar view saves each to the signed-in account;
 * a bare link opens on it after a reload; a link naming a layout wins and
 * saves nothing; neither page overflows.
 */
async function rememberedViews(page) {
  const saved = async () =>
    (await page.evaluate(async () => (await fetch('/api/v1/session')).json())).preferences
  // React Aria hides the radio input itself; a reader presses its label.
  const pick = (name) =>
    page.getByRole('radio', { name, exact: true }).locator('xpath=ancestor::label[1]').click()
  // The Library's layout control is folded behind Filters on a phone.
  const unfold = async () => {
    const filters = page.getByRole('button', { name: 'Filters', exact: true })
    await page.getByRole('heading', { level: 1 }).first().waitFor()
    if (await filters.isVisible() && await filters.getAttribute('aria-expanded') === 'false') {
      await filters.click()
    }
  }
  const shown = (name) =>
    page.getByRole('radio', { name, exact: true, checked: true }).waitFor({ state: 'attached' })
  const overflows = () => page.evaluate(() => document.documentElement.scrollWidth > innerWidth)
  const settled = async (check, message) => {
    for (let attempt = 0; attempt < 50; attempt += 1) {
      if (check(await saved())) return
      await page.waitForTimeout(100)
    }
    throw new Error(message)
  }

  await open(page, `${stack.solarr}/library`)
  await unfold()
  await pick('Table')
  await settled((preferences) => preferences?.library?.default_layout === 'table',
    'switching to the table did not remember it')

  await open(page, `${stack.solarr}/calendar`)
  await pick('Month')
  await settled((preferences) => preferences?.pages?.calendar?.view === 'month',
    'switching to the month did not remember it')

  await open(page, `${stack.solarr}/library`)
  await page.reload()
  // Fails by deadline when a bare Library link does not open on the table.
  await unfold()
  await shown('Table')
  if (await overflows()) throw new Error('the Library overflows')
  const libraryShot = `${outDirectory}/remembered-library-${viewportName}.png`
  await page.screenshot({ path: libraryShot })

  await open(page, `${stack.solarr}/calendar`)
  await page.reload()
  await shown('Month')
  if (await overflows()) throw new Error('the calendar overflows')
  const calendarShot = `${outDirectory}/remembered-calendar-${viewportName}.png`
  await page.screenshot({ path: calendarShot })

  await open(page, `${stack.solarr}/library?view=list`)
  await unfold()
  await shown('List')
  await page.waitForTimeout(500)
  if ((await saved())?.library?.default_layout !== 'table') {
    throw new Error('arriving by a link changed what is remembered')
  }

  // Leave the built-in views for the checks that follow.
  await page.evaluate(() => fetch('/api/v1/session/preferences', {
    body: JSON.stringify({ library: { default_layout: null }, pages: { calendar: null } }),
    headers: { 'Content-Type': 'application/json' },
    method: 'PATCH',
  }))
  return { calendarShot, libraryShot }
}

/**
 * Library view options: one Options popover per layout fits the
 * viewport, table columns are shown and reordered by keyboard with focus kept on
 * the moved field, the reordered table and each poster size draw without
 * document overflow, and every choice is saved to the account.
 */
async function libraryOptions(page) {
  const overflows = () => page.evaluate(() => document.documentElement.scrollWidth > innerWidth)
  const views = async () => {
    const library = (await page.evaluate(async () => (await fetch('/api/v1/session')).json()))
      .preferences?.library
    return library?.views_by_kind?.movie ?? library?.views
  }
  const unfold = async () => {
    const filters = page.getByRole('button', { name: 'Filters', exact: true })
    await page.getByRole('heading', { level: 1 }).first().waitFor()
    if (await filters.isVisible() && await filters.getAttribute('aria-expanded') === 'false') {
      await filters.click()
    }
  }
  const openOptions = async (title) => {
    await unfold()
    await page.getByRole('button', { name: 'Options', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: title })
    await dialog.waitFor()
    const box = await dialog.boundingBox()
    const width = await page.evaluate(() => innerWidth)
    if (box === null || box.x < 0 || box.x + box.width > width) {
      throw new Error(`${title} does not fit the viewport`)
    }
    if (await overflows()) throw new Error(`${title} overflows the page`)
    return dialog
  }
  const headers = () =>
    page.locator('thead th').evaluateAll((cells) =>
      cells.map((cell) => (cell.textContent ?? '').replace(/[▲▼↕]/gu, '').trim()),
    )
  const shots = {}

  await open(page, `${stack.solarr}/library?view=table`)
  const table = await openOptions('Table options')
  shots.tableOptions = `${outDirectory}/library-options-table-${viewportName}.png`
  await page.screenshot({ path: shots.tableOptions })
  // Keyboard only: Space shows a column, Enter on Up moves it.
  await table.getByRole('checkbox', { name: 'Size on disk' }).focus()
  await page.keyboard.press('Space')
  const up = table.getByRole('button', { name: 'Move Size on disk up' })
  await up.waitFor()
  await up.focus()
  // Each press waits for the moved field's button to hold focus again, as a
  // reader sees the move land before pressing again.
  for (let press = 0; press < 2; press += 1) {
    await page.keyboard.press('Enter')
    await page.waitForFunction(
      () => document.activeElement?.getAttribute('aria-label') === 'Move Size on disk up',
    )
  }
  const focused = await page.evaluate(() => document.activeElement?.getAttribute('aria-label'))
  if (focused !== 'Move Size on disk up') throw new Error(`focus left the moved field: ${focused}`)
  await page.keyboard.press('Escape')
  await table.waitFor({ state: 'detached' })
  const drawn = await headers()
  const at = drawn.indexOf('Size on disk')
  if (at === -1 || drawn[at + 1] !== 'Missing' || drawn[at + 2] !== 'Monitoring') {
    // Some headers are folded into cards on a phone; the table rule applies wide.
    if (viewportName === 'desktop') throw new Error(`unexpected column order: ${drawn.join(', ')}`)
  }
  if (await overflows()) throw new Error('the reordered table overflows')
  shots.table = `${outDirectory}/library-options-table-reordered-${viewportName}.png`
  await page.screenshot({ fullPage: true, path: shots.table })
  // Saves run one at a time, so the last may still be on its way.
  let columns = []
  for (let attempt = 0; attempt < 20 && columns.at(-3) !== 'size'; attempt += 1) {
    if (attempt > 0) await page.waitForTimeout(250)
    columns = (await views())?.table?.columns ?? []
  }
  if (columns.at(-3) !== 'size') throw new Error(`saved columns: ${JSON.stringify(columns)}`)

  await open(page, `${stack.solarr}/library?view=poster`)
  for (const size of ['Small', 'Large', 'Medium']) {
    const dialog = await openOptions('Poster options')
    if (size === 'Small') {
      shots.posterOptions = `${outDirectory}/library-options-poster-${viewportName}.png`
      await page.screenshot({ path: shots.posterOptions })
    }
    await dialog.getByRole('radio', { name: size, exact: true }).locator('xpath=ancestor::label[1]').click()
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'detached' })
    await page.waitForFunction(
      (want) => document.querySelector('[data-testid="library-targets-posters"]')?.className
        .includes(`poster-card-${want}`),
      { sm: 'sm', lg: 'lg', md: 'md' }[{ Small: 'sm', Large: 'lg', Medium: 'md' }[size]],
    )
    if (await overflows()) throw new Error(`${size} posters overflow`)
    shots[`poster${size}`] = `${outDirectory}/library-posters-${size.toLowerCase()}-${viewportName}.png`
    await page.screenshot({ fullPage: true, path: shots[`poster${size}`] })
    if (size === 'Small' && viewportName !== 'desktop') {
      // Small posters are the densest grid; check the common phone widths too.
      const original = page.viewportSize()
      for (const width of [360, 390]) {
        await page.setViewportSize({ height: original?.height ?? 844, width })
        if (await overflows()) throw new Error(`Small posters overflow at ${width}px`)
        const card = await page.locator('[data-testid="library-targets-posters"] > li').first().boundingBox()
        shots[`posterSmall${width}`] = `${outDirectory}/library-posters-small-${width}.png`
        shots[`posterSmall${width}Width`] = card?.width ?? null
        await page.screenshot({ path: shots[`posterSmall${width}`] })
      }
      if (original !== null) await page.setViewportSize(original)
    }
  }
  let size = null
  for (let attempt = 0; attempt < 20 && size !== 'medium'; attempt += 1) {
    if (attempt > 0) await page.waitForTimeout(250)
    size = (await views())?.poster?.size ?? null
  }
  if (size !== 'medium') throw new Error(`poster size was not saved: ${size}`)
  return { shots, columns }
}

async function runSmoke(page) {
  const routes = JSON.parse(process.env.WEB_VERIFY_ROUTES ?? '["/library"]')
  if (
    !Array.isArray(routes) ||
    routes.length === 0 ||
    routes.some((route) =>
      typeof route !== 'string' || !route.startsWith('/') ||
      route.startsWith('//') || route.includes('\\') ||
      new URL(route, stack.solarr).origin !== new URL(stack.solarr).origin,
    )
  ) {
    throw new Error('smoke routes must be nonempty local paths')
  }
  const checks = (process.env.WEB_VERIFY_CHECKS ?? 'titles,accessibility,layout,keyboard').split(',')
  const actions = {
    titles: () => documentTitles(page, routes, stack.solarr),
    identifiers: () => identifiers(page, routes, stack.solarr),
    accessibility: () => accessibility(page, routes),
    layout: () => narrow(page, routes),
    alignment: () => formAlignment(page),
    'notifier-events': () => notifierEvents(page),
    monitoring: () => monitoringPreset(page),
    'cutoff-filter': () => cutoffFilter(page),
    tags: () => nativeTags(page),
    'role-access': () => roleAccess(page),
    'health-grouping': () => healthGrouping(page),
    'loading-language': () => loadingLanguage(page),
    'remembered-views': () => rememberedViews(page),
    'activity-tabs': () => activityTabs(page),
    aliases: () => seriesAliases(page),
    'search-outcome': () => searchOutcome(page),
    'hand-search': () => handSearch(page),
    'quality-sizes': () => qualitySizes(page),
    'held-controls': () => heldControls(page),
    'settings-keyboard': () => settingsKeyboard(page),
    'name-refusal': () => nameRefusal(page),
    'library-options': () => libraryOptions(page),
    'background-activity': () => backgroundActivity(page),
    'queue-selection': () => queueSelection(page),
    'selection-layout': () => selectionLayout(page),
    'row-geometry': () => rowGeometry(page),
    'sidebar-pinned': () => sidebarPinned(page),
    'shell-layout': () => shellLayout(page, routes),
    'library-removal': () => libraryRemoval(page),
    'manual-import': () => manualImport(page),
    'file-organization': () => fileOrganization(page, outDirectory),
    audiobooks: () => audiobooks(page, outDirectory),
    'cleanup-review': () => cleanupReview(page, outDirectory),
    requests: () => requests(page, outDirectory),
    'request-title': () => requestTitle(page, outDirectory),
    'request-calendar': () => requestCalendar(page, outDirectory),
    'requester-library-link': () => requesterLibraryLink(page, outDirectory),
    'requester-form': () => requesterForm(page, outDirectory),
    'requests-admin': () => requestsAdmin(page, outDirectory),
    'requests-off': () => requestsOff(page, outDirectory),
    keyboard: () => {
      if (!process.env.WEB_VERIFY_LIBRARY) throw new Error('smoke keyboard needs WEB_VERIFY_LIBRARY')
      return keyboard(page, `${process.env.WEB_VERIFY_LIBRARY}/keyboard-only`)
    },
    loading: async () => {
      // A full navigation resets the query cache populated by the route checks.
      // Settings has no library data to prefetch; every selected data route must
      // issue a delayed request or this cannot claim to test its loading state.
      await page.mouse.move(0, 0)
      await open(page, `${stack.solarr}/settings`)
      return pendingChrome(page, routes, stack.solarr, 4000, true)
    },
  }
  if (checks.some((name) => !Object.hasOwn(actions, name)) || new Set(checks).size !== checks.length) {
    throw new Error('unknown or duplicate smoke check')
  }
  const evidence = { signIn: await step('signIn', () => journeys.signIn(page)) }
  if (!evidence.signIn.ok) return evidence
  // An accessible not-found page or redirect is not a pass for the requested route.
  for (const [index, route] of routes.entries()) {
    const name = `route:${route}`
    evidence[name] = await step(name, async () => {
      await open(page, `${stack.solarr}${route}`)
      if (
        new URL(page.url()).pathname !== new URL(route, stack.solarr).pathname ||
        await page.getByRole('heading', { name: 'Not found', exact: true }).count() > 0
      ) {
        throw new Error(`requested route ${route} did not render: ${page.url()}`)
      }
      const screenshot = `${outDirectory}/route-${index}.png`
      await page.screenshot({ path: screenshot })
      return { route, screenshot }
    })
    if (!evidence[name].ok) return evidence
  }
  for (const name of checks) {
    evidence[name] = await step(name, actions[name])
    if (!evidence[name].ok) break
  }
  return evidence
}

/** No step may hang the run: a stalled browser must still leave evidence. */
const STEP_DEADLINE_MS = Number(process.env.WEB_VERIFY_STEP_DEADLINE_MS ?? 600_000)

function deadline(name) {
  return new Promise((_, reject) => {
    setTimeout(
      () => reject(new Error(`${name} did not finish within ${STEP_DEADLINE_MS}ms`)),
      STEP_DEADLINE_MS,
    ).unref()
  })
}

function bounded(promise, ms = 15_000) {
  let timer
  const expired = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`no answer within ${ms}ms`)), ms)
  })
  return Promise.race([promise, expired]).finally(() => clearTimeout(timer))
}

async function step(name, body) {
  const started = Date.now()
  console.log(`${engineName}/${mode}: starting ${name}`)
  try {
    const result = await Promise.race([body(), deadline(name)])
    return { elapsedMs: Date.now() - started, ok: true, result }
  } catch (error) {
    // What the page said when it failed, kept beside the evidence: a timeout
    // waiting for a word is unreadable without the words that were there.
    const shot = `${outDirectory}/${mode}-${engineName}-${name.replaceAll(/[^\w.-]/gu, '_')}.png`
    // Bounded, and the reason kept: a renderer that stopped answering is the
    // one case where these reads fail, and then why they failed is the evidence.
    const said = await bounded(page.evaluate(() => document.body.innerText.slice(0, 4000))).catch(
      (reason) => `(page text unreadable: ${String(reason?.message ?? reason)})`,
    )
    const shotError = await bounded(page.screenshot({ path: shot, timeout: 15_000 })).then(
      () => null,
      (reason) => String(reason?.message ?? reason),
    )
    return {
      elapsedMs: Date.now() - started,
      error: String(error?.stack ?? error),
      ok: false,
      pageCrashes: [...pageCrashes],
      screenshot: shotError === null ? shot : null,
      screenshotError: shotError ?? undefined,
      url: page.url(),
      visibleText: said,
    }
  }
}

const engine = engines[engineName]
if (engine === undefined) throw new Error(`unknown browser ${engineName}`)

const browser = await engine.launch()
const browserVersion = browser.version()
const context = await browser.newContext({ viewport })
const trace = process.env.WEB_VERIFY_TRACE
if (trace) await context.tracing.start({ screenshots: true, snapshots: true, sources: true })
const page = await context.newPage()
page.setDefaultTimeout(60_000)
page.setDefaultNavigationTimeout(60_000)
const consoleErrors = []
const pageErrors = []
// Recorded with the page they happened on: "nineteen console errors" is not
// something anybody can act on, and the route is most of the diagnosis.
page.on('console', (message) => {
  if (message.type() === 'error') consoleErrors.push({ text: message.text(), url: page.url() })
})
// A renderer crash leaves in-flight calls unanswered rather than failed, so it
// is recorded where it happens and reported with whichever step it stalled.
const pageCrashes = []
page.on('crash', () => {
  pageCrashes.push({ at: new Date().toISOString(), url: page.url() })
  console.error(`page crashed at ${page.url()}`)
})
const requestFailures = []
page.on('requestfailed', (request) => {
  requestFailures.push({
    failure: request.failure(),
    method: request.method(),
    resourceType: request.resourceType(),
    url: request.url(),
  })
})
page.on('pageerror', (error) => {
  const entry = { text: String(error), url: page.url() }
  pageErrors.push(entry)
  consoleErrors.push(entry)
})
// A page can render perfectly while a whole feature answers 5xx behind it —
// the artwork route did exactly that until this run — so what the host
// answered is recorded beside what the page said, and a server error is a
// failure rather than console noise nobody reads.
const serverErrors = []
page.on('response', (response) => {
  // The requester checks fail a stubbed source on purpose.
  if (response.status() === 503 && UNAVAILABLE_READ.test(response.url())) return
  if (response.status() >= 500) serverErrors.push({ status: response.status(), url: response.url() })
})

let evidence
try {
  if (mode === 'journeys') evidence = await runJourneys(page)
  else if (mode === 'failures') evidence = await runFailures(page)
  else if (mode === 'quality') evidence = await runQuality(page)
  else if (mode === 'tier0') evidence = await runTier0(page)
  else if (mode === 'scale') evidence = await runScale(page)
  else if (mode === 'smoke') evidence = await runSmoke(page)
  else throw new Error(`unknown mode ${mode}`)
} finally {
  try {
    if (trace) await context.tracing.stop({ path: trace })
  } finally {
    await browser.close()
  }
}

if (mode === 'smoke') {
  const errors = [
    ...pageErrors,
    ...consoleErrors.filter(({ text }) => /hydrat|minified react error/iu.test(text)),
  ]
  evidence.runtime = { ok: errors.length === 0, errors }
}

if (serverErrors.length > 0) {
  console.error(`FAILED host answered ${serverErrors.length} server errors`)
  for (const failure of serverErrors.slice(0, 10)) {
    console.error(`  ${failure.status} ${failure.url}`)
  }
}

const document = {
  browser: engineName,
  serverErrors,
  requestFailures,
  consoleErrors,
  mode,
  steps: evidence,
  version: browserVersion,
  viewport: { name: viewportName, ...viewport },
}
writeFileSync(out, `${JSON.stringify(document, null, 2)}\n`)

const failed = Object.entries(evidence).filter(([, value]) => value.ok === false)
for (const [name, value] of failed) console.error(`FAILED ${name}: ${value.error}`)
console.log(`${engineName}/${mode}: ${Object.keys(evidence).length - failed.length} passed, ${failed.length} failed -> ${out}`)
process.exit(failed.length === 0 && serverErrors.length === 0 ? 0 : 1)
