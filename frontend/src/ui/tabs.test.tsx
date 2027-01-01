import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { Tabs } from './tabs'

afterEach(cleanup)

const items = [
  { id: 'movies', label: 'Movies' },
  { id: 'series', label: 'TV' },
] as const

test('underline Tabs keep -mb-px and overflow-y-hidden on the tablist rather than the tabs', async () => {
  const onSelect = vi.fn()
  render(
    <Tabs
      items={items}
      label="Media type"
      onSelect={onSelect}
      selectedId="movies"
      variant="underline"
    >
      <div>Panel</div>
    </Tabs>,
  )

  const tablist = screen.getByRole('tablist', { name: 'Media type' })
  expect(tablist).toHaveClass('overflow-x-auto', 'overflow-y-hidden', '-mb-px')
  expect(tablist.parentElement).toHaveClass('border-b', 'border-border')

  const moviesTab = within(tablist).getByRole('tab', { name: 'Movies' })
  expect(moviesTab).not.toHaveClass('-mb-px')

  await userEvent.click(within(tablist).getByRole('tab', { name: 'TV' }))
  expect(onSelect).toHaveBeenCalledWith('series')
})

test('pill Tabs set overflow-y-hidden alongside overflow-x-auto', () => {
  render(
    <Tabs items={items} label="Sections" onSelect={vi.fn()} selectedId="movies" variant="pills">
      <div>Panel</div>
    </Tabs>,
  )

  const tablist = screen.getByRole('tablist', { name: 'Sections' })
  expect(tablist).toHaveClass('overflow-x-auto', 'overflow-y-hidden')
})
