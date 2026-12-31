import { fireEvent, screen } from '@testing-library/react'
import { expect, test, vi } from 'vite-plus/test'

import { renderApp } from '../../test/render'
import { HorizontalStripPanel } from './horizontal-strip'

test('HorizontalStripPanel shows step controls only when overflowing and scrolls on click', async () => {
  renderApp(
    <HorizontalStripPanel title="Cast & crew">
      <div>Actor A</div>
      <div>Actor B</div>
    </HorizontalStripPanel>,
  )
  const panel = await screen.findByRole('region', { name: 'Cast & crew' })
  const region = panel.querySelector('[data-strip-scroller]')
  if (!(region instanceof HTMLElement)) throw new Error('missing strip scroller')
  Object.defineProperty(region, 'clientWidth', { configurable: true, value: 300 })
  Object.defineProperty(region, 'scrollWidth', { configurable: true, value: 900 })
  Object.defineProperty(region, 'scrollLeft', { configurable: true, value: 0, writable: true })
  const scrollBy = vi.fn()
  Object.defineProperty(region, 'scrollBy', { configurable: true, value: scrollBy })

  fireEvent.scroll(region)

  const prev = screen.getByRole('button', { name: 'Previous in Cast & crew' })
  const next = screen.getByRole('button', { name: 'Next in Cast & crew' })
  expect(prev).toBeDisabled()
  expect(next).toBeEnabled()

  fireEvent.click(next)
  expect(scrollBy).toHaveBeenCalledWith({ behavior: 'smooth', left: 240 })
})
