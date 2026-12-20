/**
 * How dates and times read for this reader, as Sonarr's Settings →
 * UI dates offer. `null` is the language's own; relative dates are on until
 * turned off.
 *
 * The choices are applied where a date is formatted, not at each call: a call
 * asks for a plain date (`short`/`medium`) or a spelled-out one (`long`/`full`)
 * and gets the reader's style of that kind, so no page can forget them.
 */

export type DateStyleChoice = 'short' | 'medium' | 'long'
export type LongDateStyleChoice = 'long' | 'full'
export type HourCycleChoice = 'h12' | 'h23'

export type DateDisplay = {
  dateStyle: DateStyleChoice | null
  longDateStyle: LongDateStyleChoice | null
  hourCycle: HourCycleChoice | null
  relativeDates: boolean | null
}

export const noDateDisplay: DateDisplay = {
  dateStyle: null,
  hourCycle: null,
  longDateStyle: null,
  relativeDates: null,
}

/**
 * `relative` marks a date that stands alone, such as a cell or a heading, so
 * it may read "Today" instead. A date inside a sentence never sets it.
 */
export type DateFormatOptions = Intl.DateTimeFormatOptions & { relative?: boolean }

const DAY_MS = 24 * 60 * 60 * 1000

/** Whole calendar days from `now` to `value`, in local time. */
function daysFrom(value: Date, now: Date): number {
  const midnight = (day: Date) => new Date(day.getFullYear(), day.getMonth(), day.getDate())
  return Math.round((midnight(value).getTime() - midnight(now).getTime()) / DAY_MS)
}

export function formatDate(
  locale: string,
  display: DateDisplay,
  value: Date,
  options: DateFormatOptions = {},
  now: Date = new Date(),
): string {
  const { relative, ...asked } = options
  const styled: Intl.DateTimeFormatOptions = { ...asked }
  if (
    Object.keys(asked).length === 0 ||
    asked.dateStyle === 'short' ||
    asked.dateStyle === 'medium'
  ) {
    // No options at all is Intl's plain date, so it is the plain style too.
    if (display.dateStyle !== null) styled.dateStyle = display.dateStyle
  } else if (asked.dateStyle === 'long' || asked.dateStyle === 'full') {
    if (display.longDateStyle !== null) styled.dateStyle = display.longDateStyle
  }
  const timed = asked.timeStyle !== undefined || asked.hour !== undefined
  // A date in another time zone (a UTC calendar day) is not "today" here.
  if (relative === true && display.relativeDates !== false && !timed && !asked.timeZone) {
    const days = daysFrom(value, now)
    if (Math.abs(days) <= 1) {
      const word = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' }).format(days, 'day')
      return word.charAt(0).toLocaleUpperCase(locale) + word.slice(1)
    }
  }
  if (timed && display.hourCycle !== null)
    return withClock(locale, styled, display.hourCycle, value)
  return new Intl.DateTimeFormat(locale, styled).format(value)
}

/**
 * A time on the reader's clock. A `timeStyle` is spelled out as its parts:
 * a 24-hour language's short time pattern keeps its two-digit hour on a
 * 12-hour clock ("03:04 PM"), where the parts write "3:04 PM". A date asked
 * alongside is written by its own style, since `dateStyle` cannot be mixed
 * with parts.
 */
function withClock(
  locale: string,
  { dateStyle, timeStyle, ...rest }: Intl.DateTimeFormatOptions,
  hourCycle: HourCycleChoice,
  value: Date,
): string {
  if (timeStyle === undefined) {
    return new Intl.DateTimeFormat(locale, { ...rest, dateStyle, hourCycle }).format(value)
  }
  const time = new Intl.DateTimeFormat(locale, {
    ...rest,
    hour: 'numeric',
    hourCycle,
    minute: '2-digit',
    ...(timeStyle === 'short' ? {} : { second: '2-digit' }),
    ...(timeStyle === 'long' || timeStyle === 'full' ? { timeZoneName: 'short' } : {}),
  }).format(value)
  if (dateStyle === undefined) return time
  return `${new Intl.DateTimeFormat(locale, { ...rest, dateStyle }).format(value)}, ${time}`
}
