import { expect, test } from 'vite-plus/test'

import { comparableName } from './subject'

/**
 * Each pair is one the host's `comparable_name` (NFKC, `str.strip`,
 * `casefold`) was asked about; the field must agree with it both ways.
 */
test.each([
  ['ΟΔΟΣ', 'οδοσ'],
  ['ᾈ', 'ἀι'],
  ['STRASSE', 'straße'],
  ['ẞ', 'ss'],
  ['Ꭰ', 'ꭰ'],
  ['Kids\u0085', 'kids'],
  [' Ｎｅｗｚｎａｂ ', 'newznab'],
])('the host reads %j and %j as one name', (left, right) => {
  expect(comparableName(left)).toBe(comparableName(right))
})

test.each([
  ['ı', 'i'],
  ['Kids\ufeff', 'Kids'],
])('the host reads %j and %j as two names', (left, right) => {
  expect(comparableName(left)).not.toBe(comparableName(right))
})
