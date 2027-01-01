import { expect, test } from 'vite-plus/test'

import type { RemainingRequests } from '../../api/reads'
import { resolveActiveKind } from './use-requests-view'

const entry = (kind: string, setUp = true): RemainingRequests => ({
  canRequest: true,
  coverAspect: 'poster',
  kind,
  left: 3,
  setUp,
  weeklyLimit: 5,
})

test('returns asked kind when it is allowed', () => {
  expect(resolveActiveKind('series', undefined, [entry('movie'), entry('series')])).toBe('series')
})

test('returns first valid allowed kind from legacy comma-separated asked kind', () => {
  expect(
    resolveActiveKind('series,movie', undefined, [
      entry('movie'),
      entry('series'),
      entry('audiobook'),
    ]),
  ).toBe('series')
})

test('falls through legacy all or unknown asked kind to saved preference', () => {
  const allowed = [entry('movie'), entry('series'), entry('audiobook')]
  expect(resolveActiveKind('all', ['audiobook'], allowed)).toBe('audiobook')
  expect(resolveActiveKind('podcast', ['series'], allowed)).toBe('series')
})

test('returns first valid allowed kind from legacy multi-kind saved preference', () => {
  expect(
    resolveActiveKind(
      undefined,
      ['podcast', 'audiobook', 'series'],
      [entry('movie'), entry('series'), entry('audiobook')],
    ),
  ).toBe('audiobook')
})

test('defaults to the first set-up allowed kind when nothing is asked or saved', () => {
  expect(resolveActiveKind(undefined, null, [entry('movie', false), entry('series', true)])).toBe(
    'series',
  )
})

test('falls back to the first allowed kind when none are set up', () => {
  expect(
    resolveActiveKind(undefined, null, [entry('movie', false), entry('audiobook', false)]),
  ).toBe('movie')
})

test('returns empty string when no kinds are allowed', () => {
  expect(resolveActiveKind('movie', ['series'], [])).toBe('')
})
