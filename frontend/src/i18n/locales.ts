import { setupI18n, type Messages } from '@lingui/core'

import { messageKeys, type MessageKey } from './catalog'
import { messages as pseudoMessages } from './catalogs/en-XA/messages'
import { messages as sourceMessages } from './catalogs/en/messages'

export const sourceLocale = 'en'
/** BCP 47 private-use pseudo-locale, the same tag Chrome and Android use. */
export const pseudoLocale = 'en-XA'

export type LocaleTag = typeof sourceLocale | typeof pseudoLocale

export function isLocaleTag(value: string | null | undefined): value is LocaleTag {
  return value === sourceLocale || value === pseudoLocale
}

export function catalogFor(locale: LocaleTag): Messages {
  return locale === pseudoLocale ? pseudoMessages : sourceMessages
}

const pseudoI18n = setupI18n({
  locale: pseudoLocale,
  messages: { [pseudoLocale]: pseudoMessages },
})

/** Compatibility projection for component tests; Lingui owns its contents. */
export const pseudoCatalog = Object.fromEntries(
  messageKeys.map((key) => [key, pseudoI18n.t(key)]),
) as Readonly<Record<MessageKey, string>>

/**
 * `en-XA` is not a locale `Intl` knows, so dates, numbers and sizes format
 * against the source language while the strings around them are pseudo text.
 */
export function formattingLocale(locale: LocaleTag): string {
  return locale === pseudoLocale ? sourceLocale : locale
}

/** URL wins over the browser so a reviewer can share a pseudo-locale link. */
export function detectLocale(search: string, languages: readonly string[] = []): LocaleTag {
  const requested = new URLSearchParams(search).get('locale')
  if (isLocaleTag(requested)) return requested
  return languages.some((language) => language.toLowerCase() === pseudoLocale.toLowerCase())
    ? pseudoLocale
    : sourceLocale
}
