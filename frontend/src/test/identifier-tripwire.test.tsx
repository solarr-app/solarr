import { act, render } from '@testing-library/react'
import { expect, test } from 'vite-plus/test'

import { takeIdentifierFindings } from './identifier-tripwire'

// Keys exactly as the host's builders make them (`target_key_from_external_ids`
// and `item_key_from_external_ids` in `solarr/library_writes.py`): a series on
// TVDB 70726, a movie on TMDB 329865, an episode on TVDB 127396.
// `tests/test_identifier_pattern.py` checks this pattern against those builders.
const seriesKey = 'series:v1:W1sidHZkYiIsIjcwNzI2Il1d'
const movieKey = 'movie:v1:W1sidG1kYiIsIjMyOTg2NSJdXQ'
const itemKey = 'item:v1:W1sidHZkYiIsIjEyNzM5NiJdXQ'
const operation = '0f8e2b7c4d6a41e3b5c9d8e7f6a5b4c3'

// Each tripping case unmounts before reading, so what the watch saw is the
// only evidence left and the suite-wide check after the test stays quiet.

test('a key or uuid in visible text trips the tripwire', () => {
  const { unmount } = render(
    <p>
      tv/{seriesKey}: no indexer answered; movie/{movieKey}; {operation}
    </p>,
  )
  unmount()
  const seen = takeIdentifierFindings().join('\n')
  expect(seen).toContain(seriesKey)
  expect(seen).toContain(operation)
})

test('a movie key alone trips the tripwire', () => {
  const { unmount } = render(<p>{`${movieKey}: refused`}</p>)
  unmount()
  expect(takeIdentifierFindings()).toEqual([expect.stringContaining(movieKey)])
})

test('a key in an accessible name trips the tripwire', () => {
  const { unmount } = render(
    <button aria-label={`Forget the file recorded for ${itemKey}?`} type="button" />,
  )
  unmount()
  expect(takeIdentifierFindings()).toEqual([
    expect.stringContaining(`aria-label on <button> "${itemKey}"`),
  ])
})

test('a key shown and replaced within the test still trips the tripwire', () => {
  const { rerender, unmount } = render(<p>{`${seriesKey}: refused`}</p>)
  rerender(<p>{'Babylon 5: refused'}</p>)
  unmount()
  expect(takeIdentifierFindings()).toEqual([expect.stringContaining(seriesKey)])
})

test('a key added and removed within one act still trips the tripwire', () => {
  // Detached by the time the observer runs: no ancestors of its own to judge.
  act(() => {
    const text = document.createTextNode(`${seriesKey}: refused`)
    document.body.append(text)
    text.remove()
    const line = document.createElement('p')
    line.append(document.createElement('span'))
    line.firstChild?.appendChild(document.createTextNode(itemKey))
    document.body.append(line)
    line.remove()
  })
  const seen = takeIdentifierFindings().join('\n')
  expect(seen).toContain(seriesKey)
  expect(seen).toContain(itemKey)
})

test('a key added and removed inside marked details stays allowed', () => {
  const { container, unmount } = render(<div data-identifiers="allowed" />)
  act(() => {
    const text = document.createTextNode(seriesKey)
    container.firstElementChild?.append(text)
    text.remove()
  })
  unmount()
  expect(takeIdentifierFindings()).toEqual([])
})

test('titles, provider slugs and marked technical details pass', () => {
  render(
    <div>
      <p>Babylon 5 — S01E01: no indexer answered</p>
      <p>jellyfin-2</p>
      <details data-identifiers="allowed">
        <summary>Technical details</summary>
        <code>{seriesKey}</code>
      </details>
    </div>,
  )
  expect(takeIdentifierFindings()).toEqual([])
})
