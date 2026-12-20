import { expect, test } from 'vite-plus/test'

import { messages } from './catalogs/en/messages'

/**
 * Visible copy names things by title, so no message may take a value
 * whose name says it is an internal identifier. A `{title}`, `{release}` or
 * `{name}` is what a person reads; `{id}`, `{key}`, `{target}`, `{acquisition}`,
 * `{uuid}` and `{operation}` are what the host addresses writes by.
 */
const IDENTIFIER_PLACEHOLDERS = new Set(['id', 'key', 'target', 'acquisition', 'uuid', 'operation'])

/**
 * Every placeholder a compiled message interpolates, plural branches included.
 * A compiled message is a string or a list of parts; a part is text or a
 * token `[name]` / `[name, format, { branch: parts }]`.
 */
function placeholders(message: unknown): string[] {
  if (!Array.isArray(message)) return []
  return message.flatMap((part: unknown) => {
    if (!Array.isArray(part)) return []
    const [name, , branches] = part as [unknown, unknown, unknown]
    const nested =
      branches !== null && typeof branches === 'object'
        ? Object.values(branches).flatMap(placeholders)
        : []
    return typeof name === 'string' ? [name, ...nested] : nested
  })
}

test('the placeholder reader finds values inside plain and plural messages', () => {
  expect(placeholders(['Remove ', ['title'], '?'])).toEqual(['title'])
  expect(
    placeholders([['count', 'plural', { one: ['#', ' of ', ['key']], other: ['#'] }]]),
  ).toEqual(['count', 'key'])
})

test('no visible message interpolates an internal identifier', () => {
  const offenders = Object.entries(messages).flatMap(([id, message]) =>
    placeholders(message)
      .filter((name) => IDENTIFIER_PLACEHOLDERS.has(name))
      .map((name) => `${id}: {${name}}`),
  )
  expect(offenders).toEqual([])
})
