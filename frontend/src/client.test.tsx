import { afterEach, beforeEach, expect, test, vi } from 'vite-plus/test'

/** The client entry hydrates once the reader's catalog is here, or cannot be. */

const pseudoMessages = './i18n/catalogs/en-XA/messages'
const hydrateRoot = vi.hoisted(() => vi.fn())
vi.mock('react-dom/client', () => ({ hydrateRoot }))
vi.mock('@tanstack/react-start/client', () => ({ StartClient: () => null }))

beforeEach(() => {
  vi.resetModules()
  hydrateRoot.mockClear()
})

afterEach(() => {
  window.history.replaceState({}, '', '/')
  vi.doUnmock(pseudoMessages)
})

test('an ordinary visit hydrates without asking for the en-XA catalog', async () => {
  const asked = vi.fn()
  vi.doMock(pseudoMessages, () => {
    asked()
    return { messages: {} }
  })
  await import('./client')
  await vi.waitFor(() => expect(hydrateRoot).toHaveBeenCalledOnce())
  expect(asked).not.toHaveBeenCalled()
})

test('a pseudo-locale visit hydrates only once its catalog is here', async () => {
  window.history.replaceState({}, '', '/library?locale=en-XA')
  let arrive = () => {}
  const arrived = new Promise<void>((resolve) => {
    arrive = resolve
  })
  const asked = vi.fn()
  vi.doMock(pseudoMessages, async (importOriginal) => {
    asked()
    await arrived
    return importOriginal()
  })
  await import('./client')
  await vi.waitFor(() => expect(asked).toHaveBeenCalled())
  expect(hydrateRoot).not.toHaveBeenCalled()
  arrive()
  await vi.waitFor(() => expect(hydrateRoot).toHaveBeenCalledOnce())
  const { loadedLocale } = await import('./i18n/catalog-loader')
  expect(loadedLocale('en-XA')).toBe('en-XA')
})

test('a catalog that cannot be fetched leaves the document in English', async () => {
  window.history.replaceState({}, '', '/library?locale=en-XA')
  vi.doMock(pseudoMessages, () => {
    throw new Error('Failed to fetch dynamically imported module')
  })
  await import('./client')
  await vi.waitFor(() => expect(hydrateRoot).toHaveBeenCalledOnce())
  const { loadedLocale } = await import('./i18n/catalog-loader')
  const { createI18n } = await import('./i18n/i18n-context')
  expect(loadedLocale('en-XA')).toBe('en')
  expect(createI18n('en-XA').t('nav.library')).toBe('Library')
})
