import { beforeAll, expect, test } from 'vite-plus/test'

import { loadCatalog } from './catalog-loader'
import { fieldLabel } from './host-words'
import { createI18n } from './i18n-context'
import { pseudoLocale, sourceLocale } from './locales'

beforeAll(() => loadCatalog(pseudoLocale))

const { t } = createI18n(sourceLocale)

test('a bundled plugin field reads as a translated label', () => {
  expect(fieldLabel(t, 'base_url')).toBe('Base URL')
  expect(fieldLabel(t, 'api_key')).toBe('API key')
  expect(fieldLabel(t, 'timeout')).toBe('Timeout (seconds)')
  expect(fieldLabel(t, 'surface')).toBe('Payload format')
  expect(fieldLabel(createI18n(pseudoLocale).t, 'base_url')).toContain('⟦')
})

test('an unknown field name reads as its own words', () => {
  expect(fieldLabel(t, 'webhook_url')).toBe('Webhook URL')
  expect(fieldLabel(t, 'seed-ratio')).toBe('Seed ratio')
  expect(fieldLabel(t, 'priority')).toBe('Priority')
  expect(fieldLabel(t, 'webhookUrl')).toBe('Webhook URL')
  expect(fieldLabel(t, 'Base_URL')).toBe('Base URL')
  expect(fieldLabel(t, 'ipv4_address')).toBe('Ipv4 address')
  expect(fieldLabel(t, '__')).toBe('__')
})
