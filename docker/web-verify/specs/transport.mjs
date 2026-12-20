/** Controlled browser transport failures, followed by real host recovery. */
import { signIn, stack } from './journeys.mjs'

function require(condition, message) {
  if (!condition) throw new Error(message)
}

async function libraryReady(page) {
  await page.getByRole('link', { name: 'Blade Runner', exact: true }).first().waitFor()
  require(!new URL(page.url()).pathname.endsWith('/login'), 'transport loss discarded the session')
  return page.getByRole('heading', { level: 1 }).innerText()
}

/** The stored session survives an unreachable host and an explicit retry. */
export async function transportRecovery(page) {
  await signIn(page)
  const abort = (route) => route.abort('connectionfailed')
  await page.route('**/api/v1/**', abort)
  let unreachable
  try {
    await page.goto(`${stack.solarr}/library`, { waitUntil: 'domcontentloaded' })
    const alert = page.getByRole('alert').filter({ hasText: 'Cannot reach this host' })
    await alert.waitFor()
    unreachable = await alert.innerText()
    require(!new URL(page.url()).pathname.endsWith('/login'), 'unreachable host became a logout')
  } finally {
    await page.unroute('**/api/v1/**', abort)
  }
  await page.getByRole('button', { name: 'Try again', exact: true }).click()
  const recoveredHeading = await libraryReady(page)

  // Hold the list read until its actual pending announcement is visible.
  // Release and drain before navigation so cancellation cannot mask the result.
  let release
  const held = new Promise((resolve) => { release = resolve })
  const active = new Set()
  const delay = async (route) => {
    const request = (async () => { await held; await route.continue() })()
    active.add(request)
    try { await request } finally { active.delete(request) }
  }
  await page.route('**/api/v1/library?*', delay)
  let pending
  try {
    await page.reload({ waitUntil: 'domcontentloaded' })
    const status = page.getByRole('status').filter({ hasText: /Loading.*library/i })
    await status.first().waitFor()
    pending = await status.first().innerText()
    require(await page.getByRole('heading', { level: 1 }).isVisible(), 'slow read lost its heading')
    if (await page.getByRole('button', { name: 'Sections', exact: true }).isVisible()) {
      await page.getByRole('button', { name: 'Sections', exact: true }).click()
      await page.getByRole('navigation').first().waitFor()
      await page.keyboard.press('Escape')
    } else {
      require(await page.getByRole('navigation').first().isVisible(), 'slow read lost its navigation')
    }
  } finally {
    release()
    while (active.size > 0) await Promise.all(active)
    await page.unroute('**/api/v1/library?*', delay)
  }
  await libraryReady(page)
  return { unreachable, recoveredHeading, pending, retryActions: 1, sessionPreserved: true }
}
