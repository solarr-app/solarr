import { expect, test } from 'vite-plus/test'

import { Route } from './calendar'

test('an agenda length is read from the URL, and an earlier start link keeps its fortnight', () => {
  const validate = Route.options.validateSearch as (search: Record<string, unknown>) => unknown

  // Unstated, the view and length are the reader's remembered ones (ADR-0068).
  expect(validate({ anchor: '2026-10-24' })).toMatchObject({ days: undefined, view: undefined })
  expect(validate({ anchor: '2026-10-24', days: '30' })).toMatchObject({ days: 30 })
  expect(validate({ anchor: '2026-10-24', days: '9' })).toMatchObject({ days: undefined })
  // A link from before views always meant that day's two-week agenda.
  expect(validate({ start: '2026-10-01' })).toEqual(
    expect.objectContaining({ anchor: '2026-10-01', days: 14, view: 'agenda' }),
  )
})
