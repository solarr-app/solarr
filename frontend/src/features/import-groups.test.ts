import { expect, test } from 'vite-plus/test'

import type { ManualImportFileResponse } from '../api/generated/types.gen'
import { separate } from './import-groups'

const file: ManualImportFileResponse = {
  candidates: [],
  match: 'unmatched',
  parts: [],
  path: 'Dune/01.mp3',
  proposal: null,
  reading: null,
  reason: 'name the files',
  size: 3,
}

test('a unit taken apart is its files, and a file left alone in it stays listed', () => {
  const parts = [
    { path: 'Dune/01.mp3', position: 0, size: 1 },
    { path: 'Dune/02.mp3', position: 1, size: 2 },
  ]

  expect(separate({ ...file, parts }).map(({ path }) => path)).toEqual([
    'Dune/01.mp3',
    'Dune/02.mp3',
  ])
  expect(separate(file)).toEqual([file])
})
