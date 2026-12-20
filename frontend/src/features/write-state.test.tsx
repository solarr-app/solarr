import { render, screen } from '@testing-library/react'
import { expect, test } from 'vite-plus/test'

import { WriteState } from './write-state'

/**
 * A write is feedback for a control just pressed, so unlike a read's loader
 * its pending state does not wait out the loader delay.
 */
test('a pending write is drawn at once, not after the loader delay', () => {
  const { container } = render(
    <WriteState
      error={null}
      failedTitle="Search failed"
      isPending
      onDismiss={() => undefined}
      subject="the search"
    />,
  )
  expect(screen.getByRole('status')).toHaveTextContent('Loading the search…')
  expect(container.querySelector('[data-pending-shown]')).not.toBeNull()
  expect(container.querySelector('[data-indeterminate-bar]')).not.toBeNull()
})
