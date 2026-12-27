/**
 * Tier 0 of the UI audit, as a run rather than a paragraph.
 *
 * A UI audit on 2026-08-25 found fourteen defects that only a live run shows. Most of them are now covered by the frontend unit suite, but five are
 * statements about a rendered page that jsdom cannot make: what the tab is
 * called, how tall a target is, what the console says, and what is on screen
 * while a read is still in flight. Those five live here, so a regression fails
 * a run instead of waiting for somebody to look.
 *
 * Every function throws on a violation. The runner turns a throw into a failed
 * step with a screenshot, which is the whole point: these are assertions, not
 * measurements written down for a human to judge.
 */

import { open } from './quality.mjs'

/** A route's chrome is its landmarks and its heading — everything but the data. */
async function chrome(page) {
  return page.evaluate(() => ({
    heading: document.querySelector('h1')?.textContent?.trim() ?? '',
    headings: document.querySelectorAll('h1').length,
    headingInMain: document.querySelector('main h1') !== null,
    mainChars: document.querySelector('main')?.innerText?.trim().length ?? 0,
    nav: document.querySelector('nav') !== null,
    title: document.title,
  }))
}

/**
 * L5: every route names itself in the tab.
 *
 * The audit found `"Solarr"` on all ten routes, which makes ten open tabs
 * indistinguishable and the back button unreadable. A route is required to
 * carry a name of its own *and* the host's, and no two routes may share one.
 */
export async function documentTitles(page, routes, base) {
  const titles = {}
  for (const route of routes) {
    await open(page, `${base}${route}`)
    const seen = await chrome(page)
    if (seen.title === 'Solarr' || !seen.title.includes('Solarr')) {
      throw new Error(`${route} is titled "${seen.title}", not "<page> · Solarr"`)
    }
    if (seen.headings !== 1) {
      throw new Error(`${route} rendered ${seen.headings} h1 elements, not exactly one`)
    }
    // The page names itself in the content; the top bar holds only
    // global things.
    if (!seen.headingInMain) {
      throw new Error(`${route} renders its h1 outside the content region`)
    }
    // A route that redirects (`/` lands on the library) is the
    // page it lands on, not a second page sharing its title.
    titles[new URL(page.url()).pathname] = seen.title
  }
  const duplicates = Object.entries(titles).filter(
    ([route, title]) =>
      Object.entries(titles).some(([other, seen]) => other !== route && seen === title),
  )
  if (duplicates.length > 0) {
    throw new Error(`routes share a title: ${JSON.stringify(Object.fromEntries(duplicates))}`)
  }
  return titles
}

/**
 * L4: a target's heading is the target.
 *
 * The audit found the literal string `"Title"` as the `h1` of every target
 * page, with the real name demoted to an `h2`, so a screen reader announced
 * "Title, heading level 1" on every series. The word itself is the assertion:
 * the fallback the route carries while its read is in flight used to be
 * exactly that, and it survived four commits of the fix.
 */
export async function targetHeadings(page, targets, base) {
  const headings = {}
  for (const { route, title } of targets) {
    await open(page, `${base}${route}`)
    const seen = await chrome(page)
    // The target's own title, not the route's static name: "Title" — what the
    // audit found and what the pending fallback said for four commits after
    // the fix — fails this by not being the title of anything.
    if (!seen.heading.includes(title)) {
      throw new Error(`${route} is headed "${seen.heading}", not by its own title "${title}"`)
    }
    headings[route] = seen.heading
  }
  return headings
}

/**
 * L2: the page stands while the host is slow.
 *
 * With every read delayed, a route must still render its nav, its heading and
 * its tab name; the audit found `main.innerText` empty on every data route.
 * The navigation is client-side on purpose — a reader who is already in the
 * application is the case that was broken.
 */
export async function pendingChrome(page, routes, base, delayMs = 4000, requireReads = false) {
  const observed = {}
  const active = new Set()
  let delayedReads = 0
  await page.route('**/api/v1/**', async (route) => {
    delayedReads += 1
    const delayed = (async () => {
      await new Promise((resume) => setTimeout(resume, delayMs))
      await route.continue()
    })()
    active.add(delayed)
    try {
      await delayed
    } finally {
      active.delete(delayed)
    }
  })
  try {
    for (const route of routes) {
      delayedReads = 0
      try {
        await page.evaluate((href) => {
          window.history.pushState({}, '', href)
          window.dispatchEvent(new PopStateEvent('popstate'))
        }, route)
        // Long before the reads can answer, and long enough for the route's own
        // chrome to have rendered if it renders at all.
        await page.waitForTimeout(Math.min(1000, delayMs / 4))
        if (requireReads && delayedReads === 0) {
          throw new Error(`${route} issued no delayed API request; loading state was not exercised`)
        }
        const seen = await chrome(page)
        seen.nav = await page.getByRole('navigation', { name: 'Sections', exact: true }).isVisible()
        if (!seen.nav) {
          const trigger = page.getByRole('button', { name: 'Sections', exact: true })
          if (await trigger.isVisible()) {
            await trigger.click()
            seen.nav = await page.getByRole('navigation', { name: 'Sections', exact: true }).isVisible()
            await page.keyboard.press('Escape')
          }
        }
        if (requireReads && active.size === 0) {
          throw new Error(`${route} finished its delayed requests before loading chrome was checked`)
        }
        if (!seen.nav || seen.heading.length === 0 || seen.mainChars === 0) {
          throw new Error(
            `${route} is blank while its reads are pending: ` +
              `nav=${seen.nav} heading="${seen.heading}" main=${seen.mainChars} chars`,
          )
        }
        if (seen.title === 'Solarr') {
          throw new Error(`${route} has no name of its own while pending`)
        }
        observed[route] = { ...seen, delayedReads }
      } finally {
        // Finish this route's delayed reads before the next client-side
        // navigation can cancel them underneath their pending handlers.
        while (active.size > 0) await Promise.all(active)
      }
    }
  } finally {
    await page.unroute('**/api/v1/**')
  }
  return observed
}

/**
 * A section's own toggle: the first one in a heading. Its rows ("Details for
 * S01E02") and its actions carry `aria-expanded` too, and say nothing about
 * whether the section is open.
 */
const SECTION_TOGGLE = 'h3 button[aria-expanded]'

/**
 * L7: a target renders bounded output whatever its size.
 *
 * The audit measured 4743 px and 173 checkboxes at 1440×900 on a four-series
 * library, every season expanded and every row reading "No file". Sections
 * that are closed must render no rows at all, so the ceiling holds for a
 * target with hundreds of items rather than only for a small one.
 */
/** Everything a target page costs, as the page itself reports it. */
async function measure(page) {
  return page.evaluate((sectionToggle) => {
    // Section toggles only. Appearance controls (Preferences, sign-in) are React Aria
    // menu triggers, and a closed one carries aria-expanded="false" too — a
    // document-wide count would report "a section is collapsed" on a movie,
    // which has no sections at all.
    const sections = [...document.querySelectorAll('[data-testid^="target-group-"]')]
    const closed = sections.filter((section) => {
      const toggle = section.querySelector(sectionToggle)
      if (toggle === null) throw new Error(`${section.dataset.testid} has no toggle in its heading`)
      return toggle.getAttribute('aria-expanded') === 'false'
    })
    return {
      checkboxes: document.querySelectorAll('input[type=checkbox]').length,
      closed: closed.length,
      height: document.body.scrollHeight,
      open: sections.length - closed.length,
      rows: document.querySelectorAll('table tbody tr').length,
      // Rows inside a section whose own toggle says it is closed. The bound
      // rests entirely on a closed section rendering nothing.
      rowsWhileClosed: closed.reduce(
        (total, section) => total + section.querySelectorAll('tbody tr').length,
        0,
      ),
      sections: sections.length,
    }
  }, SECTION_TOGGLE)
}

export async function boundedTarget(page, route, base, items, ceiling) {
  await open(page, `${base}${route}`)
  const measured = await measure(page)

  // What "bounded" means for a target smaller than the row budget is that it
  // renders its own items and no more. The budget itself only says something
  // about a target big enough to cross it.
  const rowCeiling = Math.min(ceiling.rows, items)
  if (measured.rows > rowCeiling) {
    throw new Error(
      `${route} rendered ${measured.rows} rows for ${items} items, over the ${rowCeiling} ceiling`,
    )
  }
  if (measured.rowsWhileClosed > 0) {
    throw new Error(
      `${route} rendered ${measured.rowsWhileClosed} rows inside closed sections; ` +
        'a collapsed section that still costs its rows bounds nothing',
    )
  }
  // The height ceiling is not a floor: no target of any size has business
  // crossing it, and on a small library it is the only ceiling that can fire.
  if (measured.height > ceiling.height) {
    throw new Error(`${route} is ${measured.height}px tall, over the ${ceiling.height}px ceiling`)
  }

  // A section is closed on purpose rather than waiting for a target large
  // enough that the page closes one itself: on a small library every section
  // opens, and an assertion about closed sections that never sees one is not
  // an assertion. Collapsing one here is what a person does, and what has to
  // take its rows out of the document.
  const collapsed = await collapseOneSection(page)
  if (collapsed !== null && collapsed.rowsWhileClosed > 0) {
    throw new Error(
      `${route} kept ${collapsed.rowsWhileClosed} rows in a section a reader closed; ` +
        'a collapsed section that still costs its rows bounds nothing',
    )
  }
  // Only a section that was open could fail to close. A target whose sections
  // are all closed already — one season past the page's open-row budget, or a
  // target with nothing wanted — is the bound working, and the measurement
  // above already proved those sections cost no rows.
  if (measured.open > 0 && collapsed === null) {
    throw new Error(`${route} has ${measured.open} open sections but none could be closed`)
  }

  if (items <= ceiling.rows) return { ...measured, collapsed, exercisedCeiling: false }
  if (measured.sections > 0 && measured.closed === 0) {
    throw new Error(`${route} has ${items} items and left all ${measured.sections} sections open`)
  }
  return { ...measured, collapsed, exercisedCeiling: true }
}

/** Walk the seeded four-season run, including rows outside the initial page. */
export async function largeTargetSelection(page, base, viewports, ceiling) {
  const original = page.viewportSize()
  const results = []
  try {
    for (const [viewport, size] of Object.entries(viewports)) {
      await page.setViewportSize(size)
      await open(page, `${base}/library/tv/bounded-series`)
      const initial = await measure(page)
      if (initial.height > ceiling.height || initial.rows > ceiling.rows) {
        throw new Error(`${viewport} large-target initial bound failed: ${JSON.stringify(initial)}`)
      }
      const expectedPages = viewport === 'desktop' ? 1 : 3
      if (viewport === 'desktop' && (initial.rows !== 24 || initial.open !== 1)) {
        throw new Error('desktop must initially show the first 24 episodes in one open season')
      }
      const seen = new Set()
      let disclosures = 0
      let nextPages = 0
      for (let season = 1; season <= 4; season += 1) {
        let seasonPages = 0
        const section = page.getByTestId(`target-group-season-${season}`)
        const toggle = section.getByRole('button', { name: new RegExp(`^Season ${season} `) })
        if ((await toggle.getAttribute('aria-expanded')) !== 'true') {
          await toggle.press('Enter')
          disclosures += 1
        }
        const prefix = `Choose S${String(season).padStart(2, '0')}E`
        const choices = section.getByRole('checkbox', { name: new RegExp(`^${prefix}`) })
        await choices.first().waitFor({ state: 'attached' })
        if (season === 1) await choices.first().press('Space')
        while (true) {
          const names = await choices.evaluateAll((nodes) => nodes.map((node) => node.getAttribute('aria-label')))
          for (const name of names) {
            if (name === null || seen.has(name)) throw new Error('paged episode is unnamed or repeated')
            seen.add(name)
          }
          const next = section.getByRole('button', { name: 'Next page', exact: true })
          if ((await next.count()) === 0 || (await next.isDisabled())) break
          await next.press('Enter')
          nextPages += 1
          seasonPages += 1
          await page.waitForFunction(
            ({ old, prefix }) => [...document.querySelectorAll('input[type="checkbox"]')]
              .some((node) => node.getAttribute('aria-label')?.startsWith(prefix) && !old.includes(node.getAttribute('aria-label'))),
            { old: names, prefix },
          )
        }
        if (seasonPages !== expectedPages) {
          throw new Error(`${viewport} season ${season} used ${seasonPages} Next actions, expected ${expectedPages}`)
        }
        const last = section.getByRole('checkbox', { name: new RegExp(`^${prefix}40`) })
        await last.press('Space')
        if (!(await last.isChecked())) throw new Error('last episode could not be selected')
        const previous = section.getByRole('button', { name: 'Previous page', exact: true })
        while ((await previous.count()) > 0 && !(await previous.isDisabled())) await previous.press('Enter')
        if (season === 1 && !(await choices.first().isChecked())) throw new Error('selection was lost across pages')
        await toggle.press('Enter')
      }
      if (seen.size !== 160) throw new Error(`${viewport} reached ${seen.size} of 160 episodes`)
      results.push({ viewport, initial, reached: seen.size, disclosures, nextPages, selectionPreserved: true, input: 'keyboard' })
    }
  } finally {
    if (original !== null) await page.setViewportSize(original)
  }
  return results
}

/** Wait until this toggle itself reports closed. */
async function expectClosed(toggle) {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    if ((await toggle.getAttribute('aria-expanded')) === 'false') return
    await toggle.page().waitForTimeout(500)
  }
  throw new Error('a section did not close when its toggle was clicked')
}

/**
 * Close the first open section and measure again.
 *
 * Null when the target has no open section to close — a movie has no sections
 * at all, and a target whose sections are all closed already needs no help.
 */
async function collapseOneSection(page) {
  const toggles = page.locator(`[data-testid^="target-group-"] ${SECTION_TOGGLE}`)
  for (let index = 0; index < (await toggles.count()); index += 1) {
    const toggle = toggles.nth(index)
    if ((await toggle.getAttribute('aria-expanded')) !== 'true') continue
    await toggle.click()
    // The clicked toggle, not "some closed toggle": on a target that already had
    // a closed section, waiting for any of them would resolve immediately and
    // measure a page whose click had not landed yet.
    await expectClosed(toggle)
    return measure(page)
  }
  return null
}

/**
 * L3: no route logs a hydration mismatch.
 *
 * The prerendered shell used to carry one route's heading, so every other
 * route logged React error #418 once per load — nothing broken, but the tree
 * re-rendered on every visit and the console was useless for finding anything
 * else. React's production build reports these as a numbered error with a
 * link, so the number is what is matched.
 */
export async function consoleClean(page, routes, base) {
  const noisy = []
  const seen = []
  // Detached again below: the runner keeps its own console listener for the
  // whole run, and a second one left behind would double-count every later
  // step's messages.
  const onConsole = (message) => {
    if (message.type() === 'error' || message.type() === 'warning') seen.push(message.text())
  }
  const onError = (error) => seen.push(String(error))
  page.on('console', onConsole)
  page.on('pageerror', onError)
  try {
    for (const route of routes) await open(page, `${base}${route}`)
  } finally {
    page.off('console', onConsole)
    page.off('pageerror', onError)
  }
  for (const text of seen) {
    // A hydration mismatch (#418, #423, #425) or any React warning about one.
    if (/minified react error #(418|423|425)|hydrat/iu.test(text)) noisy.push(text)
  }
  if (noisy.length > 0) {
    throw new Error(`hydration noise on ${noisy.length} loads: ${noisy.slice(0, 3).join(' | ')}`)
  }
  return { checked: routes.length, messages: seen.length }
}

/**
 * L1: a failed read is not a logout.
 *
 * The audit aborted every `/api/**` request and watched the whole application
 * swap to the connect card, so a network problem read as "this host is closed
 * until a key opens it" and people re-entered an API key to fix their own
 * wifi. A refused request (401, 403) is the only thing that may send a reader
 * to the connect card; a request that never answered must leave them where
 * they are, with the page still around them.
 */
export async function failedReads(page, route, base) {
  await page.route('**/api/v1/**', (request) => request.abort())
  try {
    await page.evaluate((href) => {
      window.history.pushState({}, '', href)
      window.dispatchEvent(new PopStateEvent('popstate'))
    }, route)
    await page.waitForTimeout(2000)
    const seen = await chrome(page)
    const path = new URL(page.url()).pathname
    if (path.endsWith('/login')) {
      throw new Error(`a failed read sent the reader to ${path}, as if they were logged out`)
    }
    if (!seen.nav || seen.heading.length === 0) {
      throw new Error(
        `${route} lost its chrome when its reads failed: nav=${seen.nav} heading="${seen.heading}"`,
      )
    }
    return { heading: seen.heading, mainChars: seen.mainChars, path }
  } finally {
    await page.unroute('**/api/v1/**')
  }
}
