#!/usr/bin/env node
// Photograph the demo library for the README, in light and dark.
// Run by tools/readme_screenshots.py, which seeds the host and passes:
//   SOLARR_URL, SOLARR_USERNAME, SOLARR_PASSWORD, SHOTS_DIR, TITLE_ROUTE, CALENDAR_ANCHOR
// Writes SHOTS_DIR/{library,title,calendar,phone}-{light,dark}.png.
import { join } from 'node:path'
import { chromium } from '../frontend/node_modules/playwright/index.mjs'

const env = process.env
const base = env.SOLARR_URL
const desktop = { width: 1440, height: 900 }
const phone = { width: 390, height: 844 }
const shots = [
  { name: 'library', poster: true, route: '/library?view=grid', viewport: desktop, scrollTo: /^\d+ titles$/ },
  { name: 'title', poster: true, route: env.TITLE_ROUTE, viewport: desktop },
  { name: 'calendar', route: `/calendar?view=month&anchor=${env.CALENDAR_ANCHOR}`, viewport: desktop },
  { name: 'phone', poster: true, route: '/library?view=grid', viewport: phone, scale: 2, scrollTo: /^\d+ titles$/ },
]

/** Every picture in view has arrived, or the route is named in the failure. */
async function picturesLoaded(page, route, poster) {
  await page
    .waitForFunction(
      (poster) => {
        const visible = [...document.querySelectorAll('main img')]
          .filter((img) => {
            // Lazy pictures below the fold never load; only the visible ones count.
            const box = img.getBoundingClientRect()
            return box.bottom > 0 && box.top < window.innerHeight
          })
        // A page that shows a poster has not drawn until one is there.
        return (!poster || visible.length > 0) && visible.every((img) => img.complete && img.naturalWidth > 0)
      },
      poster,
      { timeout: 30_000 },
    )
    .catch(() => {
      throw new Error(`pictures on ${route} did not load within 30 s`)
    })
}

async function signIn(page) {
  await page.goto(`${base}/login`)
  await page.getByLabel('Username').fill(env.SOLARR_USERNAME)
  await page.getByLabel('Password', { exact: true }).fill(env.SOLARR_PASSWORD)
  await page.keyboard.press('Enter')
  await page.waitForURL((url) => !url.pathname.endsWith('/login'), { timeout: 15_000 })
}

const browser = await chromium.launch()
try {
  for (const colorScheme of ['light', 'dark']) {
    for (const shot of shots) {
      const context = await browser.newContext({
        colorScheme,
        reducedMotion: 'reduce',
        viewport: shot.viewport,
        deviceScaleFactor: shot.scale ?? 1,
      })
      const page = await context.newPage()
      await signIn(page)
      await page.goto(`${base}${shot.route}`, { waitUntil: 'load' })
      await page.getByRole('heading', { level: 1 }).first().waitFor({ timeout: 15_000 })
      if (shot.scrollTo) {
        // Bring the poster grid up to the top bar, the page's own controls above it.
        await page.getByText(shot.scrollTo).first().evaluate((element) => {
          // Clear of the sticky top bar, with a little air.
          element.style.scrollMarginTop = '80px'
          element.scrollIntoView({ block: 'start' })
        })
        await page.waitForTimeout(500)
      }
      await picturesLoaded(page, shot.route, shot.poster ?? false)
      // Notices from the seeding would otherwise sit over the picture.
      await page.addStyleTag({ content: '[data-sonner-toaster], [role=region][aria-label*="otification"] { display: none !important }' })
      await page.mouse.move(0, shot.viewport.height - 1)
      await page.waitForTimeout(300)
      await page.screenshot({ path: join(env.SHOTS_DIR, `${shot.name}-${colorScheme}.png`) })
      await context.close()
    }
  }
} finally {
  await browser.close()
}
