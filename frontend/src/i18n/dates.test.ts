import { expect, test } from 'vite-plus/test'

import { formatDate, noDateDisplay, type DateDisplay } from './dates'

/** Every date is written in the reader's styles, applied where it is formatted. */

const now = new Date(2026, 9, 24, 15, 4)
const write = (display: Partial<DateDisplay>, value: Date, options = {}) =>
  formatDate('en-US', { ...noDateDisplay, ...display }, value, options, now)

test("with nothing chosen a date is written as the call asks, in the language's way", () => {
  expect(write({}, now, { dateStyle: 'medium' })).toBe('Oct 24, 2026')
  expect(write({}, now, { timeStyle: 'short' })).toBe('3:04 PM')
})

test('a plain date takes the plain style and a spelled-out one the long style', () => {
  expect(write({ dateStyle: 'short' }, now, { dateStyle: 'medium' })).toBe('10/24/26')
  expect(write({ dateStyle: 'long' }, now)).toBe('October 24, 2026')
  expect(write({ longDateStyle: 'long' }, now, { dateStyle: 'full' })).toBe('October 24, 2026')
  // The plain style does not reach a spelled-out date.
  expect(write({ dateStyle: 'short' }, now, { dateStyle: 'full' })).toBe(
    'Saturday, October 24, 2026',
  )
})

test('the clock applies wherever a time is written', () => {
  expect(write({ hourCycle: 'h23' }, now, { timeStyle: 'short' })).toBe('15:04')
  expect(write({ hourCycle: 'h23' }, now, { dateStyle: 'medium', timeStyle: 'short' })).toBe(
    'Oct 24, 2026, 15:04',
  )
})

test('a date standing alone reads relative to today unless that is turned off', () => {
  const yesterday = new Date(2026, 9, 23, 1, 0)
  expect(write({}, now, { dateStyle: 'full', relative: true })).toBe('Today')
  expect(write({}, yesterday, { dateStyle: 'medium', relative: true })).toBe('Yesterday')
  expect(write({}, new Date(2026, 9, 25), { dateStyle: 'medium', relative: true })).toBe('Tomorrow')
  // Further away, and in a sentence (no `relative`), the date itself.
  expect(write({}, new Date(2026, 9, 20), { dateStyle: 'medium', relative: true })).toBe(
    'Oct 20, 2026',
  )
  expect(write({}, now, { dateStyle: 'medium' })).toBe('Oct 24, 2026')
  expect(write({ relativeDates: false }, now, { dateStyle: 'medium', relative: true })).toBe(
    'Oct 24, 2026',
  )
})

test('a 12-hour clock in a 24-hour language writes the hour as a 12-hour one does', () => {
  const german = (options: object) =>
    formatDate('de', { ...noDateDisplay, hourCycle: 'h12' }, now, options, now)
  expect(german({ timeStyle: 'short' })).toBe('3:04 PM')
  expect(german({ dateStyle: 'medium', timeStyle: 'short' })).toBe('24.10.2026, 3:04 PM')
})

test('a date in another time zone is never called today', () => {
  expect(write({}, now, { dateStyle: 'medium', relative: true, timeZone: 'UTC' })).not.toBe('Today')
})
