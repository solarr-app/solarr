/**
 * URL state validation for the read routes.
 *
 * A filter, a sort and a page number live in the URL, not in component state:
 * that is what makes a filtered view shareable, survive a reload, and be the
 * one thing a loader can prefetch. So each route validates its own search
 * parameters here and hands the rest of the page a value it can trust, and a
 * hand-edited or stale link degrades to the default view instead of erroring.
 */

export function optionalText(value: unknown): string | undefined {
  return typeof value === 'string' && value.length > 0 ? value : undefined
}

export function optionalFlag(value: unknown): boolean | undefined {
  if (typeof value === 'boolean') return value
  if (value === 'true') return true
  if (value === 'false') return false
  return undefined
}

export function flag(value: unknown): boolean {
  return optionalFlag(value) ?? false
}

export function pageNumber(value: unknown): number {
  const parsed = typeof value === 'number' ? value : Number(value)
  return Number.isInteger(parsed) && parsed >= 1 ? parsed : 1
}

export function positiveIntegers(value: unknown): readonly number[] {
  const values = Array.isArray(value)
    ? value
    : typeof value === 'string'
      ? value.split(',')
      : typeof value === 'number'
        ? [value]
        : []
  return [...new Set(values.map(Number).filter((item) => Number.isInteger(item) && item > 0))]
}

export function oneOf<TValue extends string>(
  options: readonly TValue[],
  value: unknown,
  fallback: TValue,
): TValue {
  return options.includes(value as TValue) ? (value as TValue) : fallback
}

/** A member of a host-owned vocabulary, or nothing. Never a guessed value. */
export function memberOf<TValue extends string>(
  options: readonly TValue[],
  value: unknown,
): TValue | undefined {
  return options.includes(value as TValue) ? (value as TValue) : undefined
}

const isoDate = /^\d{4}-\d{2}-\d{2}$/

export function optionalIsoDate(value: unknown): string | undefined {
  if (typeof value !== 'string' || !isoDate.test(value)) return undefined
  return Number.isNaN(Date.parse(`${value}T00:00:00Z`)) ? undefined : value
}

/** `YYYY-MM-DD` in the reader's own day, which is the day a calendar means. */
export function localIsoDate(value: Date): string {
  const month = `${value.getMonth() + 1}`.padStart(2, '0')
  const day = `${value.getDate()}`.padStart(2, '0')
  return `${value.getFullYear()}-${month}-${day}`
}

export function shiftIsoDate(value: string, days: number): string {
  const parsed = new Date(`${value}T00:00:00`)
  parsed.setDate(parsed.getDate() + days)
  return localIsoDate(parsed)
}

/**
 * How many days the agenda lists from its first. Two weeks is the
 * built-in: long enough to plan by, short enough to render.
 */
export const agendaLengths = [7, 14, 30] as const

export type AgendaDays = (typeof agendaLengths)[number]

export const BUILT_IN_AGENDA_DAYS: AgendaDays = 14

/**
 * What cuts the calendar into windows besides the view: the day a week opens
 * on, 1 (Monday) through 7 (Sunday), and the agenda's length.
 */
export type CalendarFrame = { firstDay: number; agendaDays: number }

/**
 * The three shapes the calendar window takes.
 *
 * The view is URL state rather than component state because it changes what
 * the host is asked for: a month is a different window, not a different
 * arrangement of the same one. So a link carries the view and the day it is
 * anchored to, and the window is derived from those two.
 */
export const calendarViews = ['agenda', 'week', 'month'] as const

export type CalendarView = (typeof calendarViews)[number]

/**
 * The locale's first weekday, 1 (Monday) through 7 (Sunday).
 *
 * `Intl.Locale`'s week info is what makes a grid honest in a locale that does
 * not start on Sunday, and it is the platform's answer rather than ours. Where
 * a runtime has not shipped it the ISO week (Monday) stands in, which is wrong
 * for fewer readers than hardcoding either extreme.
 */
export function firstWeekday(locale: string): number {
  type WeekInfo = { firstDay: number }
  const known = new Intl.Locale(locale) as Intl.Locale & {
    getWeekInfo?: () => WeekInfo
    weekInfo?: WeekInfo
  }
  const week = known.getWeekInfo === undefined ? known.weekInfo : known.getWeekInfo()
  return week === undefined ? 1 : week.firstDay
}

/** The `YYYY-MM-DD` the week containing `day` opens on, weeks opening on `firstDay`. */
export function startOfWeek(day: string, firstDay: number): string {
  const offset = (new Date(`${day}T00:00:00`).getDay() - (firstDay % 7) + 7) % 7
  return shiftIsoDate(day, -offset)
}

/**
 * The day a view is anchored to, normalised so that moving is arithmetic.
 *
 * A week is anchored to the day it opens on and a month to its first day, so
 * "the next one" is an addition rather than a search, and two links to the same
 * week are the same link.
 */
export function calendarAnchorOf(view: CalendarView, day: string, firstDay: number): string {
  if (view === 'week') return startOfWeek(day, firstDay)
  if (view === 'month') return `${day.slice(0, 7)}-01`
  return day
}

/** The window a view anchored at `anchor` asks the host for. */
export function calendarWindowOf(
  view: CalendarView,
  anchor: string,
  frame: CalendarFrame,
): { start: string; end: string } {
  if (view === 'week') return { end: shiftIsoDate(anchor, 6), start: anchor }
  if (view === 'month') {
    const parsed = new Date(`${anchor}T00:00:00`)
    // Day zero of the following month is the last day of this one, whatever
    // its length and whether or not it is a leap February.
    const last = localIsoDate(new Date(parsed.getFullYear(), parsed.getMonth() + 1, 0))
    // Whole weeks, so the grid is always a multiple of seven days and the page
    // can lay it out without re-deriving the locale's week itself.
    return {
      end: shiftIsoDate(startOfWeek(last, frame.firstDay), 6),
      start: startOfWeek(anchor, frame.firstDay),
    }
  }
  return { end: shiftIsoDate(anchor, frame.agendaDays - 1), start: anchor }
}

/** The same view, `steps` windows away. */
export function shiftCalendarAnchor(
  view: CalendarView,
  anchor: string,
  steps: number,
  agendaDays: number,
): string {
  if (view === 'week') return shiftIsoDate(anchor, 7 * steps)
  if (view === 'month') {
    const parsed = new Date(`${anchor}T00:00:00`)
    return localIsoDate(new Date(parsed.getFullYear(), parsed.getMonth() + steps, 1))
  }
  return shiftIsoDate(anchor, agendaDays * steps)
}

/** Every day in an inclusive window, in order. */
export function daysInWindow(start: string, end: string): readonly string[] {
  const days: string[] = []
  for (let day = start; day <= end; day = shiftIsoDate(day, 1)) days.push(day)
  return days
}
