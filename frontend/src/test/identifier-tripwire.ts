/**
 * Fails a test whose rendered page names something by internal id.
 *
 * People are shown titles, episode labels and release names; target and item
 * keys (`series:v1:…`, base64 of canonical JSON) and uuid hex are for the wire.
 * Every render is watched from the moment it mounts, so a failure line that
 * appears and is replaced within one test still counts, not only what is
 * left on the page when the test ends.
 *
 * An id may appear inside an element marked `data-identifiers="allowed"`: a
 * technical-details disclosure or a diagnostic page such as Parse. jsdom
 * computes no visibility, so a closed disclosure's content is otherwise text
 * like any other.
 */

/**
 * A target/item key or a 32-hex uuid, as the host writes them.
 *
 * Any prefix: the host prefixes a target key with its metadata kind
 * (`series:v1:…`, `movie:v1:…`) and an item key with `item`, and a new kind
 * must not slip past a list of the ones known today.
 */
export const INTERNAL_IDENTIFIER = /\b[a-z][a-z0-9-]*:v1:[A-Za-z0-9_-]{6,}|\b[0-9a-f]{32}\b/i

const NAMING_ATTRIBUTES = [
  'aria-label',
  'aria-description',
  'aria-valuetext',
  'aria-roledescription',
  'alt',
  'title',
  'placeholder',
]

const ALLOWED = '[data-identifiers="allowed"]'

let findings: string[] = []
let observer: MutationObserver | null = null

const EXEMPT = `${ALLOWED},script,style`

/**
 * Whether a node sits where an id may be shown.
 *
 * A node already removed again by the time the observer runs is detached: its
 * own ancestors end at the removed subtree, so the element it was inserted
 * into (`context`) decides. With neither, the node is judged shown — failing
 * closed, since "was shown for a moment" is exactly what the watch is for.
 */
function allowed(node: Node, context: Element | null): boolean {
  const element = node instanceof Element ? node : node.parentElement
  if (element?.closest(EXEMPT)) return true
  if (element?.isConnected) return false
  return context?.closest(EXEMPT) != null
}

function inspectValue(
  value: string | null,
  where: Node,
  what: string,
  context: Element | null = null,
): void {
  if (value === null) return
  const match = INTERNAL_IDENTIFIER.exec(value)
  if (match !== null && !allowed(where, context))
    findings.push(`${what} "${match[0]}": "${value.slice(0, 200)}"`)
}

function inspectAttributes(element: Element, context: Element | null): void {
  for (const name of NAMING_ATTRIBUTES)
    inspectValue(
      element.getAttribute(name),
      element,
      `${name} on <${element.tagName.toLowerCase()}>`,
      context,
    )
}

function inspect(node: Node, context: Element | null = null): void {
  if (node.nodeType === Node.TEXT_NODE) {
    inspectValue(node.textContent, node, 'text', context)
    return
  }
  if (!(node instanceof Element)) return
  inspectAttributes(node, context)
  const walker = document.createTreeWalker(node, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT)
  for (let current = walker.nextNode(); current !== null; current = walker.nextNode()) {
    if (current.nodeType === Node.TEXT_NODE)
      inspectValue(current.textContent, current, 'text', context)
    else if (current instanceof Element) inspectAttributes(current, context)
  }
}

/**
 * Each record's current and previous value: React commits a render and its
 * replacement before the observer runs, so the old value is the only trace
 * of a line that was shown and then rewritten.
 */
function inspectRecords(records: readonly MutationRecord[]): void {
  for (const record of records) {
    if (record.type === 'childList') {
      const context = record.target instanceof Element ? record.target : null
      record.addedNodes.forEach((node) => inspect(node, context))
    } else if (record.type === 'characterData') {
      inspectValue(record.oldValue, record.target, 'text')
      inspectValue(record.target.textContent, record.target, 'text')
    } else if (record.target instanceof Element && record.attributeName !== null) {
      const where = `${record.attributeName} on <${record.target.tagName.toLowerCase()}>`
      inspectValue(record.oldValue, record.target, where)
      inspectValue(record.target.getAttribute(record.attributeName), record.target, where)
    }
  }
}

/** Start watching the document; called before every test. */
export function watchIdentifiers(): void {
  findings = []
  observer?.disconnect()
  observer = new MutationObserver(inspectRecords)
  observer.observe(document.body, {
    attributeFilter: NAMING_ATTRIBUTES,
    attributeOldValue: true,
    attributes: true,
    characterData: true,
    characterDataOldValue: true,
    childList: true,
    subtree: true,
  })
}

/** What was seen since the watch began, clearing it; for the tripwire's own tests. */
export function takeIdentifierFindings(): string[] {
  if (observer !== null) inspectRecords(observer.takeRecords())
  inspect(document.body)
  const seen = [...new Set(findings)]
  findings = []
  return seen
}

/** Stop watching and fail when anything named by internal id was shown. */
export function assertNoIdentifiersShown(): void {
  const seen = takeIdentifierFindings()
  observer?.disconnect()
  observer = null
  if (seen.length > 0)
    throw new Error(
      `the page showed internal identifiers where a title belongs:\n${seen.join('\n')}`,
    )
}
