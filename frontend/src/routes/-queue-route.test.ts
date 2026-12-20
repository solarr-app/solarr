import { expect, test } from 'vite-plus/test'

import { Route } from './_activity.queue'

test('the default view named in the URL reads as the default, never as a host state', () => {
  // The state select names the default "unfinished"; a hand-edited or shared
  // URL carrying it must not reach the host, which knows no such state.
  const validate = Route.options.validateSearch as (search: Record<string, unknown>) => unknown

  expect(validate({ state: 'unfinished' })).toMatchObject({ state: undefined })
  expect(validate({ state: 'any' })).toMatchObject({ state: 'any' })
  expect(validate({ state: 'failed' })).toMatchObject({ state: 'failed' })
})
