/**
 * The qualification passes that are about the page rather than the journey:
 * automated accessibility, keyboard-only operation, the accessibility tree a
 * screen reader would read, and a pseudo-localized audit of every route.
 *
 * All four run against the same configured host the journeys left behind, so
 * what they inspect is a populated application rather than empty states.
 */

import { readFileSync } from 'node:fs'

import { stack } from './journeys.mjs'

/**
 * Open a route and let it finish loading.
 *
 * Not `networkidle`: this host holds a change-feed stream open for as long as
 * the page is on screen, so the network is never idle and waiting for it never
 * returns.
 *
 * Nor the main region alone, and nor a pending announcement's disappearance:
 * the shell renders `main` before the route's own lazily loaded chunk arrives,
 * and an announcement that has not been created yet is already "hidden". A
 * pass that waits on either of those measures a document holding nothing but
 * navigation — and then reports no violations, no untranslated text and a very
 * fast page, none of which is about the route. What is waited for is the
 * route's own content inside `main`, with nothing still announcing itself.
 */
export async function open(page, url) {
  await page.goto(url, { waitUntil: 'domcontentloaded' })
  await page.locator('main').first().waitFor({ state: 'visible', timeout: 60_000 })
  await page.waitForFunction(
    () => {
      const main = document.querySelector('main')
      if (main === null) return false
      const text = main.innerText.trim()
      if (text.length === 0) return false
      // The shell draws the heading before the route's own chunk arrives.
      if (text === main.querySelector('h1')?.innerText.trim()) return false
      // Strip the pseudo-locale's accents when identifying Loading and the session
      // splash; its p is a letter of its own, which normalizing leaves alone.
      // Other live regions (such as the host's online status) remain present.
      const pending = [...main.querySelectorAll('[role="status"]')].some((node) => {
        const text = (node.textContent ?? '').normalize('NFKD').replace(/\p{M}/gu, '').replaceAll('ƥ', 'p')
        return /\bLoading\b/iu.test(text) || /\bOpening Solarr\b/iu.test(text)
      })
      if (pending) return false
      return main.querySelectorAll('*').length >= 3
    },
    null,
    { timeout: 60_000 },
  )
}

const QUIET_MS = 500
// Under `tools/ui_verify.py`'s 60 s step, so a read that hangs is named.
const SETTLE_DEADLINE_MS = 30_000

/**
 * Open a route and wait until it has nothing left to read.
 *
 * `open` returns on a page's first content: its rows or a second read may still
 * be on the way, and a pass that reads the page once would then report on
 * content it never saw. The change feed never ends, so it is the one request
 * not waited for. Timings use `open`, which adds no wait of its own.
 */
async function openSettled(page, url) {
  const active = new Set()
  let changed = Date.now()
  const started = (request) => {
    if (new URL(request.url()).pathname === '/api/v1/events') return
    active.add(request)
    changed = Date.now()
  }
  const ended = (request) => {
    if (active.delete(request)) changed = Date.now()
  }
  page.on('request', started)
  page.on('requestfinished', ended)
  page.on('requestfailed', ended)
  try {
    await open(page, url)
    const deadline = Date.now() + SETTLE_DEADLINE_MS
    while (active.size > 0 || Date.now() - changed < QUIET_MS) {
      if (Date.now() > deadline) {
        const urls = [...active].map((request) => request.url())
        throw new Error(`${url} was still reading after ${SETTLE_DEADLINE_MS}ms: ${urls.join(', ')}`)
      }
      await page.waitForTimeout(50)
    }
  } finally {
    page.off('request', started)
    page.off('requestfinished', ended)
    page.off('requestfailed', ended)
  }
}

const AXE = process.env.WEB_VERIFY_AXE ?? '/repo/frontend/node_modules/axe-core/axe.min.js'
const axeSource = readFileSync(AXE, 'utf8')

/** Impacts that fail this gate. Minor and moderate are recorded, not fatal. */
const FATAL = new Set(['critical', 'serious'])

async function audit(page) {
  // Evaluated, not added as a script tag: the host's Content-Security-Policy
  // refuses inline scripts, and stays in force for what is being checked.
  await page.evaluate(axeSource)
  return page.evaluate(async () => {
    const outcome = await window.axe.run(document, { resultTypes: ['violations'] })
    return outcome.violations.map((violation) => ({
      help: violation.help,
      id: violation.id,
      impact: violation.impact,
      nodes: violation.nodes.map((node) => node.target.join(' ')).slice(0, 5),
    }))
  })
}

/** How many pixels the document, or the column that scrolls in its place, is too wide by. */
export async function overflowWidth(page) {
  return page.evaluate(() => Math.max(
    document.documentElement.scrollWidth - innerWidth,
    ...[...document.querySelectorAll('main, [role="dialog"]')].map((node) => node.scrollWidth - node.clientWidth),
  ))
}

/** Serious or critical axe findings on the page as it stands, mid-journey. */
export async function fatalFindings(page) {
  return (await audit(page)).filter((violation) => FATAL.has(violation.impact ?? ''))
}

export async function accessibility(page, routes) {
  const results = []
  for (const route of routes) {
    await openSettled(page, `${stack.solarr}${route}`)
    const run = await audit(page)
    results.push({
      route,
      violations: run,
      fatal: run.filter((violation) => FATAL.has(violation.impact ?? '')),
    })
  }
  const failed = results.filter((result) => result.fatal.length > 0)
  if (failed.length > 0) throw new Error(`fatal accessibility findings: ${JSON.stringify(failed)}`)
  return results
}

/** A phone's viewport, in CSS pixels: narrower than any supported breakpoint. */
const NARROW = { height: 844, width: 390 }
const WIDE = { height: 900, width: 1440 }

/**
 * The same routes at a phone's width.
 *
 * Two things are asked of each one: that it still has no serious or critical
 * violation — the navigation collapses at this width, and a collapsed
 * navigation is where accessible names usually go missing — and that the
 * document does not scroll sideways. Horizontal overflow is the failure a
 * narrow layout has, and it is invisible from a desktop viewport.
 */
export async function narrow(page, routes) {
  const original = page.viewportSize() ?? WIDE
  await page.setViewportSize(NARROW)
  try {
    const results = []
    for (const route of routes) {
      await openSettled(page, `${stack.solarr}${route}`)
      const run = await audit(page)
      const [overflowPx, overflowing] = await page.evaluate(() => {
        const width = document.documentElement.clientWidth
        const overflow = () => document.documentElement.scrollWidth - width
        // Whatever makes the document scroll sideways, found by hiding one
        // element at a time and asking whether the overflow went with it.
        // Reading boxes cannot find every cause — a pseudo-element has no box
        // to read — and this does not care what the cause is.
        const blame = (node, depth) => {
          if (depth > 12) return []
          for (const child of node.children) {
            const style = child.getAttribute('style') ?? ''
            child.style.display = 'none'
            const gone = overflow() <= 0
            if (style === '') child.removeAttribute('style')
            else child.setAttribute('style', style)
            if (!gone) continue
            const name = `${child.tagName.toLowerCase()}.${String(child.className || '')
              .split(' ')
              .filter(Boolean)
              .slice(0, 4)
              .join('.')}`
            return [name, ...blame(child, depth + 1)]
          }
          return []
        }
        return [
          overflow(),
          {
            bodyScrollWidth: document.body.scrollWidth,
            clientWidth: width,
            innerWidth: window.innerWidth,
            path: overflow() > 0 ? blame(document.body, 0) : [],
            scrollWidth: document.documentElement.scrollWidth,
          },
        ]
      })
      results.push({
        fatal: run.filter((violation) => FATAL.has(violation.impact ?? '')),
        overflowPx,
        overflowing,
        route,
        violations: run,
      })
    }
    const failed = results.filter((result) => result.fatal.length > 0 || result.overflowPx > 0)
    if (failed.length > 0) throw new Error(`phone layout findings: ${JSON.stringify(failed)}`)
    return { results, viewport: NARROW }
  } finally {
    await page.setViewportSize(original)
  }
}

function roundedBox(box) {
  if (box === null) return null
  return Object.fromEntries(
    Object.entries(box).map(([key, value]) => [key, Math.round(value * 10) / 10]),
  )
}

async function requiredBox(locator, subject) {
  const box = await locator.boundingBox()
  if (box === null) throw new Error(`${subject} has no rendered box`)
  return box
}

function expectAspect(box, subject) {
  const ratio = box.width / box.height
  if (Math.abs(ratio - 2 / 3) > 0.03) {
    throw new Error(`${subject} is not a 2:3 box: ${JSON.stringify(roundedBox(box))}`)
  }
}

/**
 * Responsive promises that class-name tests cannot establish.
 *
 * This measures the boxes a person actually sees at both supported layout
 * widths. It deliberately uses the populated host left by the journeys: the
 * library row has real monitoring state and both artwork states, while the add
 * result comes from the configured metadata provider rather than test markup.
 */
export async function responsiveGeometry(page) {
  const original = page.viewportSize() ?? WIDE
  const result = {}
  try {
    await page.setViewportSize(NARROW)
    // The rows measured here are the list view's; the library opens on posters.
    await open(page, `${stack.solarr}/library?view=list`)

    // Phones fold the facets behind one Filters control; open it so the
    // facets it measures are rendered.
    const toggle = page.getByRole('button', { name: /^Filters/ })
    await toggle.waitFor({ timeout: 60_000 })
    if ((await toggle.getAttribute('aria-expanded')) === 'false') await toggle.click()
    const filters = page.getByRole('group', { name: 'Filters' })
    const filterBox = await requiredBox(filters, 'phone filter bar')
    const phoneTabs = page.getByRole('tablist', { name: 'Media type' })
    const phoneTabsBox = await requiredBox(phoneTabs, 'phone Media type tablist')
    if (
      phoneTabsBox.width > filterBox.width + 2 ||
      (await phoneTabs.evaluate((node) => node.scrollWidth > node.clientWidth + 1))
    ) {
      throw new Error(
        `phone Media type tablist overflows: ${phoneTabsBox.width}px of ${filterBox.width}px`,
      )
    }
    const phoneFilters = {}
    for (const name of ['Monitoring', 'Order']) {
      const box = await requiredBox(page.getByRole('button', { name }).first(), `${name} filter`)
      phoneFilters[name] = roundedBox(box)
      if (box.width < filterBox.width - 2) {
        throw new Error(
          `${name} uses ${box.width}px of a ${filterBox.width}px phone filter row`,
        )
      }
    }

    const rows = page.locator('[data-testid="library-targets"] > li')
    const firstRow = rows.first()
    await firstRow.waitFor({ state: 'visible', timeout: 60_000 })
    // By role: the cover art is a second, aria-hidden link to the same title
    // and comes first in the row.
    const title = firstRow.getByRole('link').first()
    const monitoring = firstRow.getByText(/^(?:Not monitored|Monitored)$/).first()
    const titleBox = await requiredBox(title, 'phone library title')
    const monitoringBox = await requiredBox(monitoring, 'phone monitoring state')
    if (monitoringBox.y < titleBox.y + titleBox.height - 1 || Math.abs(monitoringBox.x - titleBox.x) > 2) {
      throw new Error(
        `phone monitoring is not below the title column: ${JSON.stringify({
          monitoring: roundedBox(monitoringBox),
          title: roundedBox(titleBox),
        })}`,
      )
    }

    const small = await firstRow.locator('[data-poster]').first().boundingBox()
    if (small === null) throw new Error('phone library row has no poster box')
    expectAspect(small, 'small poster')
    const smallStates = await rows.locator('[data-poster]').evaluateAll((nodes) =>
      [...new Set(nodes.map((node) => node.getAttribute('data-poster')))],
    )
    if (!smallStates.includes('image') || !smallStates.includes('placeholder')) {
      throw new Error(`library does not exercise image and placeholder posters: ${smallStates}`)
    }
    const smallBoxes = await rows.locator('[data-poster]').evaluateAll((nodes) =>
      nodes.map((node) => ({ height: node.getBoundingClientRect().height, width: node.getBoundingClientRect().width })),
    )
    if (smallBoxes.some((box) => Math.abs(box.width - small.width) > 1 || Math.abs(box.height - small.height) > 1)) {
      throw new Error(`small poster geometry changes with artwork state: ${JSON.stringify(smallBoxes)}`)
    }

    await open(page, `${stack.solarr}/discover?kind=movie`)
    await page.getByRole('searchbox', { name: 'Search', exact: true }).fill('Blade Runner')
    await page.getByRole('searchbox', { name: 'Search', exact: true }).press('Enter')
    const candidate = page.locator('[data-testid="request-search-results"] > li').first()
    await candidate.waitFor({ state: 'visible', timeout: 60_000 })
    const candidatePoster = await requiredBox(candidate.locator('[data-poster]'), 'discover result poster')
    const candidateTitle = await requiredBox(candidate.getByText(/Blade Runner/).first(), 'discover result title')
    expectAspect(candidatePoster, 'discover poster')
    if (candidateTitle.y < candidatePoster.y + candidatePoster.height - 1) {
      throw new Error(
        `phone discover card title is not below its poster: ${JSON.stringify({
          poster: roundedBox(candidatePoster),
          title: roundedBox(candidateTitle),
        })}`,
      )
    }
    await candidate.getByRole('button').first().click()
    const inspect = page.getByRole('dialog')
    await inspect.waitFor({ state: 'visible', timeout: 60_000 })
    // The journeys already added this title, so QuickInspect offers Open in Library.
    const candidateAction = await requiredBox(
      inspect.getByRole('link', { name: 'Open in Library', exact: true }),
      'discover result action',
    )
    const inspectBox = await requiredBox(inspect, 'discover quick inspect sheet')
    if (
      candidateAction.x < inspectBox.x - 1 ||
      candidateAction.x + candidateAction.width > inspectBox.x + inspectBox.width + 1
    ) {
      throw new Error(
        `phone discover action escapes its sheet: ${JSON.stringify({
          action: roundedBox(candidateAction),
          inspect: roundedBox(inspectBox),
        })}`,
      )
    }
    await page.keyboard.press('Escape')
    await inspect.waitFor({ state: 'hidden', timeout: 60_000 })

    const longTitle = 'A Deliberately Long Library Title for a Phone Header'
    const seeded = await page.request.post(`${stack.solarr}/api/v1/movies`, {
      data: {
        details: { monitored: true, path: `/library/movies/${longTitle}` },
        editions: [{ is_default: true, key: 'theatrical' }],
        key: 'browser-long-title',
        title: longTitle,
        year: 2026,
      },
      headers: { 'X-Api-Key': stack.solarrKey },
    })
    if (!seeded.ok()) {
      throw new Error(`long-title browser fixture answered ${seeded.status()}: ${await seeded.text()}`)
    }
    await open(page, `${stack.solarr}/library/movie/browser-long-title`)
    // The title's name is the page's h1 in the content, above its
    // poster; the top bar carries the way back, not the name.
    const header = page.locator('header')
    const heading = page.locator('main').getByRole('heading', { level: 1 })
    const headerBox = await requiredBox(header, 'phone application header')
    const headingBox = await requiredBox(heading, 'long phone page title')
    const titlePoster = await requiredBox(page.locator('main [data-poster]').first(), 'phone title poster')
    const headingText = ((await heading.textContent()) ?? '').trim()
    const viewportWidth = page.viewportSize()?.width ?? NARROW.width
    if (
      !headingText.startsWith(longTitle) ||
      (await header.getByRole('heading').count()) !== 0 ||
      (await header.getByRole('link', { name: 'Back to the library' }).count()) !== 1 ||
      headingBox.x + headingBox.width > viewportWidth ||
      titlePoster.y < headingBox.y + headingBox.height ||
      titlePoster.x > headingBox.x + 1
    ) {
      throw new Error(
        `long phone title is not the content's h1 above an unmoved poster: ${JSON.stringify({
          header: roundedBox(headerBox),
          heading: roundedBox(headingBox),
          poster: roundedBox(titlePoster),
          text: headingText,
        })}`,
      )
    }

    await page.setViewportSize(WIDE)
    await open(page, `${stack.solarr}/library?view=list`)
    const wideFilterBox = await requiredBox(page.getByRole('group', { name: 'Filters' }), 'desktop filter bar')
    const desktopTabs = page.getByRole('tablist', { name: 'Media type' })
    const desktopTabsBox = await requiredBox(desktopTabs, 'desktop Media type tablist')
    if (
      desktopTabsBox.width > wideFilterBox.width + 2 ||
      (await desktopTabs.evaluate((node) => node.scrollWidth > node.clientWidth + 1))
    ) {
      throw new Error(
        `desktop Media type tablist overflows: ${desktopTabsBox.width}px of ${wideFilterBox.width}px`,
      )
    }
    const desktopFilters = {}
    for (const name of ['Monitoring', 'Order']) {
      const box = await requiredBox(page.getByRole('button', { name }).first(), `${name} desktop filter`)
      desktopFilters[name] = roundedBox(box)
      if (box.width >= wideFilterBox.width / 2) {
        throw new Error(`${name} remains a full-row control at desktop width`)
      }
    }

    const targetHref = await page
      .locator('[data-testid="library-targets"] > li a[href^="/library/"]')
      .first()
      .getAttribute('href')
    if (targetHref === null) throw new Error('library did not expose a target route for poster geometry')
    await open(page, `${stack.solarr}${targetHref}`)
    const medium = await requiredBox(page.locator('main [data-poster]').first(), 'target poster')
    expectAspect(medium, 'medium poster')
    if (medium.width <= small.width) {
      throw new Error(`medium poster ${medium.width}px is not wider than small poster ${small.width}px`)
    }

    result.filters = { desktop: desktopFilters, phone: phoneFilters }
    result.libraryRow = {
      monitoring: roundedBox(monitoringBox),
      posterStates: smallStates,
      smallPoster: roundedBox(small),
      title: roundedBox(titleBox),
    }
    result.addResult = {
      action: roundedBox(candidateAction),
      poster: roundedBox(candidatePoster),
      title: roundedBox(candidateTitle),
    }
    result.longHeader = {
      header: roundedBox(headerBox),
      heading: roundedBox(headingBox),
      poster: roundedBox(titlePoster),
      text: headingText,
    }
    result.mediumPoster = roundedBox(medium)
    return result
  } finally {
    await page.setViewportSize(original)
  }
}

/**
 * One whole task performed without a pointer: add a root folder using only the
 * keyboard, starting from the top of the document.
 */
export async function keyboard(page, rootPath = '/library/keyboard-only') {
  await open(page, `${stack.solarr}/settings/media-management`)
  await page.evaluate(() => document.body.focus())

  const order = []
  let reached = false
  for (let step = 0; step < 40 && !reached; step += 1) {
    await page.keyboard.press('Tab')
    const focused = await focusedDescription(page)
    order.push(focused)
    // The label is uppercased by the stylesheet, so what is read back is
    // "PATH" even though the accessible name is "Path".
    reached = focused.name.trim().toLowerCase() === 'path' && focused.role === 'textbox'
  }
  if (!reached) throw new Error(`the Path field was never reached by Tab: ${JSON.stringify(order)}`)

  await page.keyboard.type(rootPath)
  // Tab to the submit control rather than pressing Enter in the field: the
  // claim is that the control is reachable, not that the form has a hotkey.
  let submitted = false
  for (let step = 0; step < 6 && !submitted; step += 1) {
    await page.keyboard.press('Tab')
    const focused = await focusedDescription(page)
    order.push(focused)
    if (focused.role === 'button' && focused.name.trim().toLowerCase() === 'add') {
      await page.keyboard.press('Enter')
      submitted = true
    } else if (focused.role === 'textbox' && focused.name.trim().toLowerCase() === 'name') {
      // The optional label, passed through on the way to Add.
      await page.keyboard.type('keyboard')
    }
  }
  if (!submitted) throw new Error('the Add control was not reachable from the Path field')
  await page
    .getByText(`${rootPath} is now a root folder.`)
    .waitFor({ state: 'visible', timeout: 60_000 })
  return { order, skipLink: order[0] ?? null }
}

async function focusedDescription(page) {
  return page.evaluate(() => {
    const element = document.activeElement
    if (element === null) return { name: '', role: '', tag: '' }
    const label =
      element.getAttribute('aria-label') ??
      (element.labels && element.labels.length > 0 ? element.labels[0].innerText : '') ??
      ''
    const role =
      element.getAttribute('role') ??
      { A: 'link', BUTTON: 'button', INPUT: 'textbox', SELECT: 'combobox' }[element.tagName] ??
      element.tagName.toLowerCase()
    return {
      name: (label || element.innerText || element.value || '').trim().slice(0, 60),
      role,
      tag: element.tagName.toLowerCase(),
    }
  })
}

/** What a screen reader is handed for a route, as an ARIA snapshot. */
export async function ariaTrees(page, routes) {
  const trees = {}
  for (const route of routes) {
    await openSettled(page, `${stack.solarr}${route}`)
    trees[route] = await page.locator('body').ariaSnapshot()
  }
  return trees
}

/**
 * Every route in the pseudo-locale, audited for text this client never
 * translated.
 *
 * Lingui brackets every rendered message with ⟦ ⟧, so text outside those
 * brackets is either a word the host owns — a path, a plugin id, a title, a
 * status the host chose — or a literal nobody put in a catalog. The host's own
 * words are read from the host itself rather than listed here, so the audit
 * does not go stale the moment a fixture changes.
 */
export async function pseudoLocalization(page, routes, hostWords) {
  const known = new Set([...hostWords].map((word) => word.toLowerCase()))
  const findings = []
  for (const route of routes) {
    findings.push(await withinRouteDeadline(route, () => auditRoute(page, route, known)))
  }
  const failed = findings.filter((result) => result.untranslated.length > 0)
  if (failed.length > 0) throw new Error(`unattributed English text: ${JSON.stringify(failed)}`)
  return findings
}

/**
 * One route's audit, bounded. ``page.evaluate`` has no timeout of its own, so a
 * renderer that stops answering would otherwise hold the whole pass until the
 * run's step deadline and leave no word of which route it was on.
 */
const ROUTE_DEADLINE_MS = 90_000

async function withinRouteDeadline(route, body) {
  let timer
  const expired = new Promise((_, reject) => {
    timer = setTimeout(
      () => reject(new Error(`${route}?locale=en-XA did not settle within ${ROUTE_DEADLINE_MS}ms`)),
      ROUTE_DEADLINE_MS,
    )
  })
  try {
    return await Promise.race([body(), expired])
  } finally {
    clearTimeout(timer)
  }
}

async function auditRoute(page, route, known) {
  await openSettled(page, `${stack.solarr}${route}?locale=en-XA`)
  if ((await page.locator('html').getAttribute('lang')) !== 'en-XA') {
    throw new Error(`${route} did not apply the requested pseudo-locale`)
  }
  const [texts, mainTexts] = await page.evaluate(() => {
    const collect = (root) => {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
      const out = []
      for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
        const parent = node.parentElement
        if (parent === null) continue
        if (['SCRIPT', 'STYLE', 'TEMPLATE'].includes(parent.tagName)) continue
        if (parent.closest('[aria-hidden="true"]') !== null) continue
        const value = (node.nodeValue ?? '').trim()
        if (value.length > 0) out.push(value)
      }
      return out
    }
    const main = document.querySelector('main')
    return [collect(document.body), main === null ? [] : collect(main)]
  })
  if (mainTexts.length === 0) throw new Error(`${route} rendered no text inside main`)
  const untranslated = []
  for (const text of texts) {
    const outside = text.replaceAll(/⟦[^⟧]*⟧/gu, ' ')
    for (const run of outside.match(/[A-Za-z][A-Za-z'’-]{2,}/gu) ?? []) {
      if (!known.has(run.toLowerCase())) untranslated.push({ run, text })
    }
  }
  // ``inMain`` is what makes a zero here mean something: a route whose own
  // region rendered nothing would otherwise audit clean on the shell alone.
  return { route, inMain: mainTexts.length, sampled: texts.length, untranslated }
}

/** Empty and legacy states whose translated copy is easy to miss on a populated host. */
export async function pseudoEdgeStates(page, hostWords) {
  const original = page.viewportSize() ?? WIDE
  const known = new Set([...hostWords, 'acq-'])
  const emptyPage = { items: [], page: 1, page_size: 12, pages: 1, total: 0 }
  const unknownHistory = {
    ...emptyPage,
    items: [
      {
        acquisition: 'acq-1',
        items: [],
        key: null,
        message: '',
        owner: null,
        position: 1,
        quality: null,
        recorded: null,
        release_title: null,
        state: 'grabbed',
        target: 'tv/forgotten',
        title: '',
      },
    ],
    total: 1,
  }
  const queueUrl = /\/api\/v1\/queue(?:\?|$)/u
  const historyUrl = /\/api\/v1\/history(?:\?|$)/u
  await page.route(queueUrl, (route) => route.fulfill({ json: emptyPage }))
  await page.route(historyUrl, (route) => route.fulfill({ json: unknownHistory }))
  try {
    const results = []
    for (const [viewport, size] of Object.entries({ desktop: WIDE, phone390x844: NARROW })) {
      await page.setViewportSize(size)
      const audited = await pseudoLocalization(page, ['/queue', '/history'], known)
      await open(page, `${stack.solarr}/queue?locale=en-XA`)
      const emptyText = ((await page.locator('main').innerText()) ?? '').trim()
      if (!emptyText.includes('⟦') || !emptyText.includes('⟧')) {
        throw new Error(`${viewport} empty queue did not render pseudo-localized copy`)
      }

      await open(page, `${stack.solarr}/history?locale=en-XA`)
      const unknownDay = page.getByRole('heading', { level: 3 })
      const unknownText = ((await unknownDay.textContent()) ?? '').trim()
      const disclosure = page.locator('details:has([data-testid="history-detail-acq-1-1"]) > summary')
      if (!unknownText.includes('⟦') || !unknownText.includes('⟧') || (await disclosure.count()) !== 1) {
        throw new Error(
          `${viewport} legacy history lost its pseudo day or acquisition disclosure: ` +
            JSON.stringify({ disclosure: await disclosure.count(), unknownText }),
        )
      }
      await disclosure.click()
      const detail = page.locator('[data-testid="history-detail-acq-1-1"]')
      if (!(await detail.isVisible())) throw new Error(`${viewport} acq-1 history detail did not open`)
      results.push({ audited, emptyQueue: true, historyDisclosure: 'acq-1', unknownDay: unknownText, viewport })
    }
    return results
  } finally {
    await page.unroute(queueUrl)
    await page.unroute(historyUrl)
    await page.setViewportSize(original)
  }
}

/**
 * A library far larger than a person's, rendered.
 *
 * The claim under test is bounded work, not speed: a page of a 10,000-target
 * library must cost what a page of a 50-target library costs, because the host
 * paginates and the client renders one page. Both numbers are recorded.
 */
export async function scale(page, expected, kind = 'movie') {
  const started = Date.now()
  // The list layout, named: a bare Library link opens on posters (ADR-0062).
  const params = new URLSearchParams({ view: 'list' })
  if (kind) params.set('kind', kind)
  await open(page, `${stack.solarr}/library?${params}`)
  // Waited for before anything is measured: a page that has not drawn its
  // rows yet would otherwise be reported as having rendered nothing, which
  // reads as very fast and means nothing.
  const total = page.getByText(/^[\d,]+ titles$/).first()
  await total.waitFor({ state: 'visible', timeout: 120_000 })
  const rows = page.locator('[data-testid="library-targets"] > li')
  await rows.first().waitFor({ state: 'visible', timeout: 120_000 })
  const readyMs = Date.now() - started

  const measured = await page.evaluate(() => {
    const list = document.querySelector('[data-testid="library-targets"]')
    const request = performance
      .getEntriesByType('resource')
      .filter((entry) => entry.name.includes('/api/v1/library?'))
      .map((entry) => Math.round(entry.duration))
    return {
      domNodes: document.getElementsByTagName('*').length,
      libraryRequestMs: request,
      renderedRows: list === null ? 0 : list.querySelectorAll(':scope > li').length,
    }
  })
  const reported = ((await total.textContent()) ?? '').trim()
  const count = Number(reported.match(/([\d,]+) titles/)?.[1].replaceAll(',', ''))
  const budgets = { domNodes: 2000, libraryRequestMs: 2500, readyMs: 3000, renderedRows: 50 }
  const result = { ...measured, budgets, expected, readyMs, reported }
  if (
    expected < 1 || count !== expected ||
    measured.renderedRows !== Math.min(expected, budgets.renderedRows) ||
    measured.domNodes > budgets.domNodes || readyMs > budgets.readyMs ||
    measured.libraryRequestMs.length === 0 ||
    measured.libraryRequestMs.some((duration) => duration > budgets.libraryRequestMs)
  ) throw new Error(`library scale budget failed: ${JSON.stringify(result)}`)
  return result
}
