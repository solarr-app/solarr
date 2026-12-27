import type { Messages } from '@lingui/core'

import { messages as sourceMessages } from './catalogs/en/messages'
import { pseudoLocale, sourceLocale, type LocaleTag } from './locales'

/**
 * The catalogs a document fetches.
 *
 * English is in the main file: the prerender and the first hydrated render need
 * it at once, and it is what a missing catalog falls back to. Every other
 * language is a dynamic import, so only a reader who asks for it downloads it.
 */
const loaders: Readonly<
  Record<Exclude<LocaleTag, typeof sourceLocale>, () => Promise<{ messages: Messages }>>
> = {
  [pseudoLocale]: () => import('./catalogs/en-XA/messages'),
}

const loaded = new Map<LocaleTag, Messages>([[sourceLocale, sourceMessages]])

/**
 * Fetches a locale's catalog. The client entry does so before it hydrates, so
 * rendering finds it here. Never rejects: without its catalog a locale reads in
 * English, and a reload tries again.
 */
export async function loadCatalog(locale: LocaleTag): Promise<void> {
  if (locale === sourceLocale || loaded.has(locale)) return
  try {
    loaded.set(locale, (await loaders[locale]()).messages)
  } catch {
    // The browser has already logged the request that failed.
  }
}

/** The messages for a locale; English where its catalog is not here. */
export function catalogFor(locale: LocaleTag): Messages {
  return loaded.get(locale) ?? sourceMessages
}

/** The locale to render for a requested one: English where its catalog is not here. */
export function loadedLocale(requested: LocaleTag): LocaleTag {
  return loaded.has(requested) ? requested : sourceLocale
}
