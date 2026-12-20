import { expect, test } from 'vitest'

import { pendingMediaInterval, type ItemMedia } from './media-analysis'

const reading = (state: ItemMedia['state']): ItemMedia => ({
  error: null,
  item: 's01e01',
  media: null,
  path: '/tv/s01e01.mkv',
  state,
})

test('only a pending file is asked about again', () => {
  for (const state of ['analysed', 'failed', 'skipped', 'missing', 'off'] as const) {
    expect(pendingMediaInterval(new Map([['s01e01', reading(state)]]), 1)).toBe(false)
  }
  expect(pendingMediaInterval(undefined, 0)).toBe(false)
})

test('a pending file is asked about less often, then not at all', () => {
  const pending = new Map([['s01e01', reading('pending')]])
  expect(pendingMediaInterval(pending, 1)).toBe(2_000)
  expect(pendingMediaInterval(pending, 3)).toBe(5_000)
  expect(pendingMediaInterval(pending, 5)).toBe(15_000)
  expect(pendingMediaInterval(pending, 10)).toBe(30_000)
  expect(pendingMediaInterval(pending, 32)).toBe(false)
})
