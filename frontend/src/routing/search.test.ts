import { expect, test } from 'vite-plus/test'

import { positiveIntegers } from './search'

test('tag URL values keep positive singleton and repeated IDs for host validation', () => {
  expect(positiveIntegers(7)).toEqual([7])
  expect(positiveIntegers(['7', 2, '7'])).toEqual([7, 2])
  expect(positiveIntegers('7,2')).toEqual([7, 2])
})
