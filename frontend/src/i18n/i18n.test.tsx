import { beforeAll, expect, test } from 'vite-plus/test'

import { english, messageKeys } from './catalog'
import { loadCatalog } from './catalog-loader'
import { createI18n } from './i18n-context'
import { detectLocale, pseudoLocale, sourceLocale } from './locales'
import { pseudoCatalog } from '../test/pseudo'

beforeAll(() => loadCatalog(pseudoLocale))

test('every source string has a pseudo-localized counterpart', () => {
  for (const key of messageKeys) {
    const pseudo = pseudoCatalog[key]
    expect(pseudo, key).toBeDefined()
    expect(pseudo, key).not.toBe(english[key])
    expect(pseudo, key).not.toBe(key)
  }
})

test('Lingui pseudo-localization lengthens strings, brackets them and keeps values intact', () => {
  const source = english['state.pending'].replace('{subject}', 'the host signal')
  const pseudo = createI18n(pseudoLocale).t('state.pending', { subject: 'the host signal' })
  expect(pseudo).toContain('the host signal')
  expect(pseudo.startsWith('⟦')).toBe(true)
  expect(pseudo.endsWith('⟧')).toBe(true)
  expect(pseudo.length).toBeGreaterThan(source.length * 1.2)
})

test('the requested locale comes from the URL first and the browser second', () => {
  expect(detectLocale('')).toBe(sourceLocale)
  expect(detectLocale('?locale=en-XA')).toBe(pseudoLocale)
  expect(detectLocale('?locale=klingon')).toBe(sourceLocale)
  expect(detectLocale('', ['en-XA', 'en-GB'])).toBe(pseudoLocale)
  expect(detectLocale('?locale=en', ['en-XA'])).toBe(sourceLocale)
})

test('the sign-in page takes the locale of the link it interrupted', () => {
  const signIn = (target: string) => `?redirect=${encodeURIComponent(target)}`
  expect(detectLocale(signIn('/library?tagIds=%5B%5D&locale=en-XA#top'))).toBe(pseudoLocale)
  expect(detectLocale(signIn('/library?locale=en'), ['en-XA'])).toBe(sourceLocale)
  expect(detectLocale(signIn('/library'), ['en-XA'])).toBe(pseudoLocale)
  expect(detectLocale(signIn('/library'))).toBe(sourceLocale)
})

test('Lingui compiles ICU plurals before feature pages depend on them', () => {
  const source = createI18n(sourceLocale)
  expect(source.t('library.itemCount', { count: 1 })).toBe('1 item')
  expect(source.t('library.itemCount', { count: 12 })).toBe('12 items')
})

test('a pseudo-locale still interpolates and still formats numbers, dates and sizes', () => {
  const pseudo = createI18n(pseudoLocale)
  const translated = pseudo.t('state.pending', { subject: 'the host signal' })
  expect(translated).toContain('the host signal')
  expect(translated).toContain('⟦')

  expect(pseudo.formatNumber(1234.5)).toBe('1,234.5')
  expect(pseudo.formatFileSize(0)).toBe('0B')
  expect(pseudo.formatFileSize(1536)).toBe('1.5kB')
  expect(pseudo.formatFileSize(53_687_091_200)).toBe('50GB')
  expect(pseudo.formatDateTime(new Date('2026-08-24T00:00:00Z'), { timeZone: 'UTC' })).toBe(
    '8/24/2026',
  )
})

test('the source catalog resolves every typed message ID to copy, never to a key', () => {
  const source = createI18n(sourceLocale)
  for (const key of messageKeys) expect(source.t(key), key).not.toBe(key)
})
