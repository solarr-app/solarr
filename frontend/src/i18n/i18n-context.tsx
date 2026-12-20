import { setupI18n, type I18n } from '@lingui/core'
import { I18nProvider as LinguiProvider } from '@lingui/react'
import {
  createContext,
  Fragment,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

import { english, type MessageKey } from './catalog'
import { formatDate, noDateDisplay, type DateDisplay, type DateFormatOptions } from './dates'
import { catalogFor, detectLocale, formattingLocale, sourceLocale, type LocaleTag } from './locales'

export type MessageValues = Readonly<Record<string, string | number>>

export type Translate = (key: MessageKey, values?: MessageValues) => string

export type I18nValue = {
  locale: LocaleTag
  t: Translate
  formatNumber: (value: number, options?: Intl.NumberFormatOptions) => string
  /** A date or time in the reader's date and clock styles. */
  formatDateTime: (value: Date, options?: DateFormatOptions) => string
  formatFileSize: (bytes: number) => string
  /** A short list in the locale's own way ("S01E01, S01E02"), for labels. */
  formatList: (values: readonly string[]) => string
  /** The underlying Lingui instance, for `<LinguiProvider>` wiring. */
  lingui: I18n
}

const I18nContext = createContext<I18nValue | null>(null)

const sizeUnits = ['byte', 'kilobyte', 'megabyte', 'gigabyte', 'terabyte'] as const

export function createI18n(locale: LocaleTag, dates: DateDisplay = noDateDisplay): I18nValue {
  const lingui = setupI18n({
    locale,
    messages: { [locale]: catalogFor(locale) },
    missing: (_locale, id) => english[id as MessageKey] ?? id,
  })
  const intlLocale = formattingLocale(locale)
  return {
    formatDateTime: (value, options) => formatDate(intlLocale, dates, value, options),
    formatFileSize: (bytes) => {
      const magnitude = bytes <= 0 ? 0 : Math.floor(Math.log(bytes) / Math.log(1024))
      const index = Math.min(magnitude, sizeUnits.length - 1)
      const unit = sizeUnits[index] ?? 'byte'
      return new Intl.NumberFormat(intlLocale, {
        maximumFractionDigits: index === 0 ? 0 : 1,
        style: 'unit',
        unit,
        unitDisplay: 'narrow',
      }).format(bytes / 1024 ** index)
    },
    formatList: (values) =>
      new Intl.ListFormat(intlLocale, { style: 'short', type: 'unit' }).format(values),
    formatNumber: (value, options) => new Intl.NumberFormat(intlLocale, options).format(value),
    lingui,
    locale,
    t: (key, values) => lingui.t(key, values),
  }
}

export function I18nProvider({
  children,
  dates = noDateDisplay,
  locale,
}: Readonly<{ children: ReactNode; dates?: DateDisplay | undefined; locale?: LocaleTag }>) {
  const detected =
    locale ?? detectLocale(globalThis.location?.search ?? '', globalThis.navigator?.languages ?? [])
  const { dateStyle, hourCycle, longDateStyle, relativeDates } = dates
  const today = useToday()
  const value = useMemo(
    () => createI18n(detected, { dateStyle, hourCycle, longDateStyle, relativeDates }),
    // A new day redraws every date, so a tab left open does not keep "Today".
    [detected, dateStyle, hourCycle, longDateStyle, relativeDates, today],
  )
  return (
    <LinguiProvider i18n={value.lingui}>
      <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
    </LinguiProvider>
  )
}

/** Today's local date, changing at the next local midnight. */
function useToday(): string {
  const key = () => new Date().toDateString()
  const [today, setToday] = useState(key)
  useEffect(() => {
    const now = new Date()
    const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1)
    const timer = setTimeout(() => setToday(key()), midnight.getTime() - now.getTime() + 1000)
    return () => clearTimeout(timer)
  }, [today])
  return today
}

const sourceI18n = createI18n(sourceLocale)

export function useI18n(): I18nValue {
  // Without a provider a component still renders source-language text, which
  // keeps single-component tests and the component state surface usable.
  return useContext(I18nContext) ?? sourceI18n
}

export function useTranslate(): Translate {
  return useI18n().t
}

/** Marks where a slot goes in a translated string; never visible text. */
const SLOT = '\u0000'

/**
 * Translate a message whose placeholders are elements, such as a link inside
 * a sentence. The whole sentence stays one message, so a locale can move the
 * link where its grammar needs it; each `slots` key is a placeholder name.
 */
export function translateRich(
  t: Translate,
  key: MessageKey,
  slots: Readonly<Record<string, ReactNode>>,
  values: MessageValues = {},
): ReactNode {
  const marked = Object.fromEntries(
    Object.keys(slots).map((name) => [name, `${SLOT}${name}${SLOT}`]),
  )
  const parts = t(key, { ...values, ...marked }).split(SLOT)
  // Split on the marker, every odd part is a slot's name.
  return parts.map((part, index) =>
    index % 2 === 1 && Object.hasOwn(slots, part) ? (
      <Fragment key={index}>{slots[part]}</Fragment>
    ) : (
      part
    ),
  )
}
