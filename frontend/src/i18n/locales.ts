export const sourceLocale = 'en'
/** BCP 47 private-use pseudo-locale, the same tag Chrome and Android use. */
export const pseudoLocale = 'en-XA'

export type LocaleTag = typeof sourceLocale | typeof pseudoLocale

export function isLocaleTag(value: string | null | undefined): value is LocaleTag {
  return value === sourceLocale || value === pseudoLocale
}

/**
 * `en-XA` is not a locale `Intl` knows, so dates, numbers and sizes format
 * against the source language while the strings around them are pseudo text.
 */
export function formattingLocale(locale: LocaleTag): string {
  return locale === pseudoLocale ? sourceLocale : locale
}

/**
 * URL wins over the browser so a reviewer can share a pseudo-locale link. The
 * sign-in page has that link in `redirect`, and speaks its language too.
 */
export function detectLocale(search: string, languages: readonly string[] = []): LocaleTag {
  const query = new URLSearchParams(search)
  const interrupted = query.get('redirect')?.match(/\?[^#]*/)?.[0]
  const requested = query.get('locale') ?? new URLSearchParams(interrupted).get('locale')
  if (isLocaleTag(requested)) return requested
  return languages.some((language) => language.toLowerCase() === pseudoLocale.toLowerCase())
    ? pseudoLocale
    : sourceLocale
}
