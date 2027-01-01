import { render, screen } from '@testing-library/react'
import { expect, test } from 'vite-plus/test'

import { candidatePosterUrl, targetPosterUrl } from '../api/artwork'
import { Poster } from './poster'

/**
 * Page owners cover same-origin images, placeholders, loading and sizing.
 * These are the opaque URL and Unicode boundaries those ordinary fixtures
 * cannot exercise.
 */

test('the two poster URLs escape the opaque halves they are given', () => {
  // An owner, a key and a metadata identifier are all opaque to this client, so
  // one containing a slash must address the route it was meant for rather than
  // inventing a path segment.
  expect(targetPosterUrl('movie', 'a/b')).toContain('/api/v1/library/movie/a%2Fb/poster')
  expect(candidatePosterUrl('tmdb', '78')).toContain('/api/v1/metadata/tmdb/78/poster')
})

test('the placeholder takes whole characters, not half of one', () => {
  render(<Poster alt="👨‍👩‍👧 家族" src={null} />)

  expect(screen.getByText('👨‍👩‍👧家')).toBeInTheDocument()
})

test('renders square 1:1 box when aspect="square" and 2:3 by default', () => {
  const { rerender } = render(<Poster alt="Dune" src="/poster" />)
  expect(screen.getByRole('img').parentElement?.className).toContain('aspect-[2/3]')
  rerender(<Poster alt="Project Hail Mary" aspect="square" src="/poster" />)
  expect(screen.getByRole('img').parentElement?.className).toContain('aspect-square')
})
