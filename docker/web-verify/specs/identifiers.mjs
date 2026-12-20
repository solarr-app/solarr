/**
 * A page names things by title, never by the host's keys.
 *
 * The rule the frontend suite applies to every render
 * (`frontend/src/test/identifier-tripwire.ts`), against a real browser and
 * host: visible text and accessible names must not carry a target/item key
 * (`series:v1:…`) or a 32-hex uuid. Text inside an element marked
 * `data-identifiers="allowed"` (a technical-details disclosure, the Parse
 * diagnostic) is exempt. Every closed disclosure is then opened and the page
 * read again, so a key one click away is found too.
 */

import { open } from './quality.mjs'

// Any key prefix: target keys carry the metadata kind (`series`, `movie`), items `item`.
export const INTERNAL_IDENTIFIER = /\b[a-z][a-z0-9-]*:v1:[A-Za-z0-9_-]{6,}|\b[0-9a-f]{32}\b/i

/** Every visible or announced occurrence on the current page. */
export function identifiersIn(page) {
  return page.evaluate((source) => {
    const pattern = new RegExp(source, 'i')
    const allowed = (element) => element.closest('[data-identifiers="allowed"]') !== null
    const shown = (element) =>
      typeof element.checkVisibility === 'function'
        ? element.checkVisibility({ checkVisibilityCSS: true })
        : element.getClientRects().length > 0
    const found = []
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
      const parent = node.parentElement
      if (parent === null || parent.closest('script,style') !== null || allowed(parent)) continue
      const text = node.textContent ?? ''
      const match = pattern.exec(text)
      // Screen-reader-only text is announced, so it counts although clipped.
      if (match !== null && (shown(parent) || parent.closest('.sr-only') !== null))
        found.push({ kind: 'text', match: match[0], text: text.slice(0, 200) })
    }
    const names = ['aria-label', 'aria-description', 'aria-valuetext', 'title', 'alt', 'placeholder']
    for (const element of document.body.querySelectorAll('*')) {
      if (allowed(element) || element.closest('[aria-hidden="true"]') !== null) continue
      for (const name of names) {
        const value = element.getAttribute(name)
        const match = value === null ? null : pattern.exec(value)
        if (match !== null)
          found.push({
            kind: name,
            match: match[0],
            tag: element.tagName.toLowerCase(),
            text: value.slice(0, 200),
          })
      }
    }
    return found
  }, INTERNAL_IDENTIFIER.source)
}

/** Throws naming each route that shows an internal identifier. */
export async function identifiers(page, routes, base) {
  const scanned = {}
  for (const route of routes) {
    await open(page, `${base}${route}`)
    const closed = await identifiersIn(page)
    const disclosures = await page.evaluate(() => {
      const details = [...document.querySelectorAll('details:not([open])')]
      for (const disclosure of details) disclosure.open = true
      return details.length
    })
    const found = [...closed, ...(await identifiersIn(page))]
    if (found.length > 0) {
      throw new Error(
        `${route} shows internal identifiers: ${JSON.stringify(found.slice(0, 10))}`,
      )
    }
    scanned[route] = { disclosuresOpened: disclosures }
  }
  return scanned
}
