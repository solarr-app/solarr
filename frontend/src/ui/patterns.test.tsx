import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Dialog, DialogTrigger, Modal } from 'react-aria-components'
import { beforeAll, expect, test, vi } from 'vite-plus/test'

import { reducedMotionQuery, storageKey } from '../design/appearance'
import { AppearanceProvider } from '../design/appearance-context'
import { english } from '../i18n/catalog'
import { loadCatalog } from '../i18n/catalog-loader'
import { createI18n, I18nProvider } from '../i18n/i18n-context'
import { expectNoAccessibilityViolations } from '../test/axe'
import { setMedia } from '../test/media'
import { Button } from './button'
import { Checkbox } from './checkbox'
import { Disclosure } from './disclosure'
import { TextField } from './field'
import { LongText } from './long-text'
import { Panel } from './panel'
import { RowActions, RowActionsInCard } from './row-actions'
import { SelectionToolbar } from './selection-toolbar'
import { EmptyState, ErrorState, LOADER_DELAY_MS, PendingSkeleton, PendingState } from './states'
import { DataTable, narrowDataQuery, wideDataQuery } from './table'
import { StatusPill, statusToneLabelKey, statusTones } from './status'

beforeAll(() => loadCatalog('en-XA'))

/** A release name is the longest unbroken token the interface has to survive. */
const longToken =
  'The.Deliberately.Overlong.Release.Name.2026.S01E01.2160p.WEB-DL.DDP5.1.Atmos.DV.HDR10Plus.H.265-SOLARRQA'

test('the pending pattern announces what is loading', () => {
  render(<PendingState subject="the host signal" />)
  expect(screen.getByRole('status')).toHaveTextContent('Loading the host signal…')
})

test('loaders are drawn only after the delay, while their status is announced at once', () => {
  vi.useFakeTimers()
  try {
    const { container } = render(
      <>
        <PendingState subject="the host signal" />
        <PendingSkeleton shape="rows" subject="the queue" />
        <PendingSkeleton shape="posters" subject="the library" />
        <PendingSkeleton shape="header" subject="the title" />
      </>,
    )
    const statuses = screen.getAllByRole('status').map((status) => status.textContent)
    expect(statuses).toEqual([
      'Loading the host signal…',
      'Loading the queue…',
      'Loading the library…',
      'Loading the title…',
    ])
    // A read that answers inside the delay never draws a loader.
    act(() => {
      vi.advanceTimersByTime(LOADER_DELAY_MS - 1)
    })
    expect(container.querySelector('[data-pending-shown]')).toBeNull()
    expect(container.querySelector('[data-skeleton]')).toBeNull()
    expect(container.querySelector('[data-indeterminate-bar]')).toBeNull()

    act(() => {
      vi.advanceTimersByTime(1)
    })
    expect(container.querySelector('[data-pending-shown]')).not.toBeNull()
    expect(container.querySelector('[data-indeterminate-bar]')).not.toBeNull()
    expect(
      [...container.querySelectorAll('[data-skeleton]')].map((node) =>
        node.getAttribute('data-skeleton'),
      ),
    ).toEqual(['rows', 'posters', 'header'])
    // The shapes are decoration; the words are what a reader hears.
    for (const skeleton of container.querySelectorAll('[data-skeleton]')) {
      expect(skeleton.querySelector(':scope > [aria-hidden="true"]')).not.toBeNull()
    }
    expect(screen.getAllByRole('status').map((status) => status.textContent)).toEqual(statuses)
    expect(container.querySelectorAll('.animate-pulse').length).toBeGreaterThan(0)
  } finally {
    vi.useRealTimers()
  }
})

test('with less motion asked for, skeletons stand still and no bar moves', () => {
  vi.useFakeTimers()
  try {
    setMedia({ [reducedMotionQuery]: true })
    const { container } = render(
      <>
        <PendingState subject="the host signal" />
        <PendingSkeleton shape="posters" subject="the library" />
      </>,
    )
    act(() => {
      vi.advanceTimersByTime(LOADER_DELAY_MS)
    })
    // Still drawn and still announced, but nothing moves.
    expect(container.querySelector('[data-skeleton="posters"]')).not.toBeNull()
    expect(screen.getByText('Loading the host signal…')).toBeInTheDocument()
    expect(container.querySelector('.animate-pulse')).toBeNull()
    expect(container.querySelector('[data-indeterminate-bar]')).toBeNull()
  } finally {
    vi.useRealTimers()
  }
})

test('the empty pattern invites an action instead of apologising', async () => {
  const { container } = render(
    <EmptyState
      action={<Button variant="primary">Add a movie</Button>}
      description="Nothing is monitored yet."
    />,
  )
  expect(screen.getByText(english['state.empty.title'])).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Add a movie' })).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('the error pattern is announced and its retry works from the keyboard', async () => {
  const retry = vi.fn()
  const user = userEvent.setup()
  render(<ErrorState description="The host refused the connection." onRetry={retry} />)

  const alert = screen.getByRole('alert')
  expect(alert).toHaveTextContent(english['state.error.title'])
  await user.tab()
  const button = screen.getByRole('button', { name: english['state.error.retry'] })
  expect(button).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(retry).toHaveBeenCalledTimes(1)
})

test('a status tone always carries its own text, so colour is never the only signal', () => {
  render(
    <>
      {statusTones.map((tone) => (
        <StatusPill key={tone} tone={tone}>
          {english[statusToneLabelKey[tone]]}
        </StatusPill>
      ))}
    </>,
  )
  for (const tone of statusTones) {
    expect(screen.getByText(english[statusToneLabelKey[tone]])).toHaveAttribute('data-tone', tone)
  }
})

test('a disabled button is not reachable and cannot be pressed', async () => {
  const press = vi.fn()
  const user = userEvent.setup()
  render(
    <>
      <Button onPress={press} isDisabled variant="primary">
        Grab release
      </Button>
      <Button variant="secondary">Next</Button>
    </>,
  )
  await user.tab()
  expect(screen.getByRole('button', { name: 'Next' })).toHaveFocus()
  await user.click(screen.getByRole('button', { name: 'Grab release' }))
  expect(press).not.toHaveBeenCalled()
})

test('a field ties its label, description and error message to the input', async () => {
  const { container } = render(
    <TextField
      description="Use the key configured for this Solarr host."
      errorMessage="That key could not open this Solarr host."
      isInvalid
      label="API key"
      type="password"
      value=""
      onChange={() => undefined}
    />,
  )
  const input = screen.getByLabelText('API key')
  expect(input).toHaveAccessibleDescription(/Use the key configured/)
  expect(input).toHaveAccessibleDescription(/could not open/)
  expect(input).toBeInvalid()
  await expectNoAccessibilityViolations(container)
})

test('a panel is a labelled region and long text stays inside it', async () => {
  const { container } = render(
    <Panel description={longToken} tone="attention" title="Upcoming">
      <p>{longToken}</p>
    </Panel>,
  )
  const region = screen.getByRole('region', { name: 'Upcoming' })
  expect(region).toHaveAttribute('data-tone', 'attention')
  expect(screen.getAllByText(longToken)).toHaveLength(2)
  expect(region.querySelector('.min-w-0')).not.toBeNull()
  await expectNoAccessibilityViolations(container)
})

test('a selection toolbar takes no room until selected and is sticky only from sm', async () => {
  const toolbarFor = (active: boolean) => (
    <SelectionToolbar active={active} label="Selected download actions">
      <Button>Remove selected</Button>
    </SelectionToolbar>
  )
  const { container, rerender } = render(toolbarFor(false))

  const toolbar = screen.getByRole('region', { name: 'Selected download actions' })
  expect(toolbar.className).not.toContain('sticky')
  // No idle hint: the only content is the collapsed, hidden actions layer.
  expect(toolbar.children).toHaveLength(1)
  expect(toolbar.firstElementChild).toHaveAttribute('aria-hidden', 'true')
  expect(screen.queryByRole('button', { name: 'Remove selected' })).not.toBeInTheDocument()
  rerender(toolbarFor(true))
  expect(screen.getByRole('region', { name: 'Selected download actions' })).toBe(toolbar)
  // On a narrow phone the wrapped actions would cover the row being chosen.
  expect(toolbar.className.split(' ')).toEqual(
    expect.arrayContaining(['sm:sticky', 'sm:top-[calc(var(--shell-bar-h,3.5rem)+0.5rem)]']),
  )
  expect(toolbar.className.split(' ')).not.toContain('sticky')
  const action = screen.getByRole('button', { name: 'Remove selected' })
  expect(action).toBeVisible()
  await userEvent.tab()
  expect(action).toHaveFocus()
  const focus = vi.spyOn(toolbar, 'focus')
  rerender(toolbarFor(false))
  expect(toolbar).toHaveFocus()
  // The idle toolbar sits above the list: scrolling to it would lose the reader's place.
  expect(focus).toHaveBeenCalledExactlyOnceWith({ preventScroll: true })
  expect(screen.queryByRole('button', { name: 'Remove selected' })).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a disclosure is a heading, states whether it is open, and toggles by key', async () => {
  const user = userEvent.setup()
  const { container } = render(
    <Disclosure
      actions={<Button variant="secondary">Monitor</Button>}
      hint="2/8 with files"
      label="Season 3"
      tone="attention"
    >
      <p>{longToken}</p>
    </Disclosure>,
  )

  // The heading is real, so a reader can jump between sections of a long page.
  expect(screen.getByRole('heading', { level: 3 })).toHaveTextContent('Season 3')
  const toggle = screen.getByRole('button', { name: 'Season 3 2/8 with files' })
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  // A section-wide control sits beside the toggle, never inside it: a button
  // nested in a button is reachable by neither.
  expect(toggle.querySelector('button')).toBeNull()

  await user.tab()
  expect(toggle).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(toggle).toHaveAttribute('aria-expanded', 'true')
  expect(screen.getByText(longToken)).toBeVisible()
  await expectNoAccessibilityViolations(container)
})

test('a pseudo-localized pattern still reads from the catalog', () => {
  render(
    <I18nProvider locale="en-XA">
      <PendingState subject="the queue" />
    </I18nProvider>,
  )
  const expected = createI18n('en-XA').t('state.pending', { subject: 'the queue' })
  expect(screen.getByRole('status').textContent).toBe(expected)
})

test('a table that scrolls sideways is reachable and named, and contains its own paint', () => {
  render(
    <DataTable
      caption="Configured quality profiles"
      columns={[{ cell: (row: { name: string }) => row.name, header: 'Name', id: 'name' }]}
      rowKey={(row) => row.name}
      rows={[{ name: 'Web' }]}
    />,
  )

  // Narrow screens scroll this region horizontally. A scroll region that
  // cannot be focused cannot be scrolled without a pointer, and `contain`
  // keeps the row controls' positioned inputs from escaping it and widening
  // the page — both were real defects the browser matrix found.
  const region = screen.getByRole('region', { name: 'Configured quality profiles' })
  expect(region).toHaveAttribute('tabindex', '0')
  expect(region.className).toContain('overflow-x-auto')
  expect(region.className).toContain('contain-paint')
  expect(region.className).toContain('min-w-0')
})

test('a narrow data table becomes one labelled ledger with reachable supporting fields', async () => {
  setMedia({ [narrowDataQuery]: true })
  const remove = vi.fn()
  const user = userEvent.setup()
  const { container } = render(
    <DataTable
      caption="Queued releases"
      columns={[
        {
          cell: (row: { name: string; size: string; source: string }) => row.name,
          header: 'Release',
          id: 'name',
          mobilePriority: 'primary',
        },
        {
          cell: (row: { name: string; size: string; source: string }) => row.size,
          header: 'Size',
          id: 'size',
          mobilePriority: 'detail',
          numeric: true,
        },
        {
          cell: (row: { name: string; size: string; source: string }) => row.source,
          header: 'Source',
          id: 'source',
        },
        {
          cell: () => <Button onPress={remove}>Remove</Button>,
          header: 'Actions',
          id: 'actions',
          mobilePriority: 'primary',
        },
      ]}
      data-testid="queue-data"
      rowKey={(row) => row.name}
      rows={[{ name: 'A long release', size: '12 GB', source: 'Indexer' }]}
    />,
  )

  expect(screen.queryByRole('table')).not.toBeInTheDocument()
  const ledger = screen.getByRole('list', { name: 'Queued releases' })
  expect(ledger).toHaveAttribute('data-testid', 'queue-data')
  expect(within(ledger).getByText('A long release')).toBeVisible()
  expect(within(ledger).queryByText('12 GB')).not.toBeVisible()
  await user.click(within(ledger).getByRole('button', { name: 'Remove' }))
  expect(remove).toHaveBeenCalledTimes(1)

  const disclosure = within(ledger).getByText('Size · Source')
  await user.click(disclosure)
  expect(within(ledger).getByText('12 GB')).toBeVisible()
  expect(within(ledger).getByText('Indexer')).toBeVisible()
  await expectNoAccessibilityViolations(container)
})

type AnatomyRow = { name: string; size: string }

function anatomyColumns(remove: () => void) {
  return [
    {
      cell: (row: AnatomyRow) => (
        <Checkbox label={`Select ${row.name}`} labelHidden onChange={() => undefined} />
      ),
      header: 'Select',
      id: 'select',
      mobilePriority: 'primary' as const,
      role: 'selection' as const,
    },
    {
      cell: (row: AnatomyRow) => row.name,
      header: 'Release',
      id: 'name',
      mobilePriority: 'primary' as const,
    },
    {
      cell: (row: AnatomyRow) => row.size,
      header: 'Size',
      id: 'size',
      mobilePriority: 'detail' as const,
    },
    {
      cell: () => (
        <RowActions>
          <Button onPress={remove}>Remove</Button>
        </RowActions>
      ),
      header: 'Actions',
      id: 'actions',
      // Actions are the row's anatomy, not a fact: even marked as a detail
      // they must never hide behind the disclosure.
      mobilePriority: 'detail' as const,
      role: 'actions' as const,
    },
  ]
}

test('a phone card puts the selection box beside its identity and keeps actions out of the details', async () => {
  setMedia({ [narrowDataQuery]: true })
  const remove = vi.fn()
  const user = userEvent.setup()
  const { container } = render(
    <DataTable
      caption="Queued releases"
      columns={anatomyColumns(remove)}
      rowKey={(row) => row.name}
      rows={[{ name: 'A long release', size: '12 GB' }]}
    />,
  )

  const card = within(screen.getByRole('list', { name: 'Queued releases' })).getByRole('listitem')
  const box = within(card).getByRole('checkbox', { name: 'Select A long release' })
  // One line for the box and the identity, rather than a line for the box.
  expect(box.closest('div.flex')).toContainElement(within(card).getByText('A long release'))
  // Reachable without opening anything, and not listed as a hidden fact.
  expect(within(card).getByRole('button', { name: 'Remove' })).toBeVisible()
  expect(within(card).getByText('12 GB')).not.toBeVisible()
  expect(card.querySelector('summary')?.textContent).toBe('Size')
  await user.click(within(card).getByRole('button', { name: 'Remove' }))
  expect(remove).toHaveBeenCalledTimes(1)
  await expectNoAccessibilityViolations(container)
})

test('a wide table still names its selection column while drawing only the boxes', async () => {
  setMedia({ [narrowDataQuery]: false })
  const { container } = render(
    <DataTable
      caption="Queued releases"
      columns={anatomyColumns(vi.fn())}
      rowKey={(row) => row.name}
      rows={[{ name: 'A long release', size: '12 GB' }]}
    />,
  )

  const header = screen.getByRole('columnheader', { name: 'Select' })
  expect(header).toHaveAttribute('scope', 'col')
  expect(within(header).getByText('Select')).toHaveClass('sr-only')
  expect(screen.getByRole('columnheader', { name: 'Actions' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Remove' })).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a table too wide for a sidebar-wide screen can become cards before the phone breakpoint', () => {
  setMedia({ [narrowDataQuery]: false, [wideDataQuery]: true })
  const props = {
    caption: 'Queued releases',
    columns: anatomyColumns(vi.fn()),
    rowKey: (row: AnatomyRow) => row.name,
    rows: [{ name: 'A long release', size: '12 GB' }],
  }
  const { unmount } = render(<DataTable {...props} ledgerBelow="wide" />)
  expect(screen.queryByRole('table')).not.toBeInTheDocument()
  expect(screen.getByRole('list', { name: 'Queued releases' })).toBeInTheDocument()
  unmount()

  // Every other table keeps its columns at the same width.
  render(<DataTable {...props} />)
  expect(screen.getByRole('table')).toBeInTheDocument()
})

test('a short host message stays plain text', () => {
  render(<LongText text="transfer is downloading" />)
  expect(screen.getByText('transfer is downloading')).toBeInTheDocument()
  expect(screen.queryByRole('button')).not.toBeInTheDocument()
})

test('a long host message previews, then opens in place to selectable full text', async () => {
  const user = userEvent.setup()
  const message = `download start failed: redirect to ${longToken.repeat(3)}`
  const { container } = render(<LongText text={message} />)

  const toggle = screen.getByRole('button', { name: english['longText.more'] })
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  // The text is rendered once; opening removes the clamp in place.
  const paragraph = screen.getByText(message)
  expect(paragraph.tagName).toBe('P')
  expect(paragraph).toHaveClass('line-clamp-2')
  expect(toggle).toHaveAttribute('aria-controls', paragraph.id)

  await user.tab()
  expect(toggle).toHaveFocus()
  await user.click(toggle)
  expect(toggle).toHaveAttribute('aria-expanded', 'true')
  expect(toggle).toHaveAccessibleName(english['longText.less'])
  expect(paragraph).not.toHaveClass('line-clamp-2')
  expect(toggle).not.toHaveTextContent(message)

  await user.click(toggle)
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  expect(toggle).toHaveAccessibleName(english['longText.more'])
  expect(paragraph).toHaveClass('line-clamp-2')
  await expectNoAccessibilityViolations(container)
})

test('LongText hides the toggle when text fits within two lines despite length', () => {
  const clientHeight = vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(44)
  const scrollHeight = vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(44)
  try {
    const overview = 'A'.repeat(200)
    render(<LongText more={english['target.overview.more']} text={overview} />)
    expect(screen.getByText(overview)).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  } finally {
    clientHeight.mockRestore()
    scrollHeight.mockRestore()
  }
})

test('LongText shows the toggle when shorter text overflows two lines', () => {
  const clientHeight = vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(44)
  const scrollHeight = vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(66)
  try {
    render(<LongText more={english['target.overview.more']} text="Short overview" />)
    expect(
      screen.getByRole('button', { name: english['target.overview.more'] }),
    ).toBeInTheDocument()
  } finally {
    clientHeight.mockRestore()
    scrollHeight.mockRestore()
  }
})

test('narrow sorting announces both directions without rendering a duplicate table', async () => {
  setMedia({ [narrowDataQuery]: true })
  const sort = vi.fn()
  const user = userEvent.setup()
  const props = {
    caption: 'Library',
    columns: [
      {
        cell: (row: { title: string }) => row.title,
        header: 'Title',
        id: 'title',
        sortable: true,
      },
    ],
    onSort: sort,
    rowKey: (row: { title: string }) => row.title,
    rows: [{ title: 'Arrival' }],
    sortLabels: { ascending: 'Ascending', descending: 'Descending', none: 'Not sorted' },
  } as const
  const { rerender } = render(
    <DataTable {...props} sort={{ columnId: 'title', descending: false }} />,
  )

  expect(screen.queryByRole('table')).not.toBeInTheDocument()
  const button = screen.getByRole('button', { name: 'Title: Ascending' })
  expect(button).toHaveAttribute('aria-pressed', 'true')
  await user.click(button)
  expect(sort).toHaveBeenCalledWith('title')

  rerender(<DataTable {...props} sort={{ columnId: 'title', descending: true }} />)
  expect(screen.getByRole('button', { name: 'Title: Descending' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
})

test('a checkbox offers a pointer target larger than the box it draws', async () => {
  render(<Checkbox label="Monitor this title" />)

  const box = await screen.findByRole('checkbox')
  const row = box.closest('label')
  const hit = row?.querySelector('[data-hit-area]')
  // jsdom applies no stylesheet, so the token class is the assertable fact --
  // the same reason contrast is asserted against the token definitions. size-6
  // is 1.5rem: the 24x24 WCAG 2.5.8 asks for, around a 16px graphic.
  expect(hit?.className).toContain('size-6')
  expect(row?.className).toContain('min-h-6')
})

test('a button disabled while it holds focus keeps focus, refusing presses, until focus leaves', async () => {
  // Save with nothing left to save, Search once its search runs.
  const press = vi.fn()
  const user = userEvent.setup()
  const { rerender } = render(
    <form onSubmit={(event) => event.preventDefault()}>
      <Button onPress={press} type="submit">
        Save
      </Button>
      <Button>Next</Button>
    </form>,
  )
  const save = screen.getByRole('button', { name: 'Save' })
  save.focus()
  await user.keyboard('{Enter}')
  expect(press).toHaveBeenCalledTimes(1)
  rerender(
    <form onSubmit={(event) => event.preventDefault()}>
      <Button isDisabled onPress={press} type="submit">
        Save
      </Button>
      <Button>Next</Button>
    </form>,
  )
  expect(save).toHaveFocus()
  expect(save).toBeEnabled()
  expect(save).toHaveAttribute('aria-disabled', 'true')
  expect(save).toHaveAttribute('type', 'button')
  await user.keyboard('{Enter}')
  await user.keyboard(' ')
  expect(press).toHaveBeenCalledTimes(1)

  // Held, it reads as disabled: no hover state for a pointer over it.
  expect(save).toHaveAttribute('data-held')
  await user.hover(save)
  expect(save).not.toHaveAttribute('data-hovered')
  expect(save).toHaveClass('opacity-55')

  await user.tab()
  expect(screen.getByRole('button', { name: 'Next' })).toHaveFocus()
  expect(save).toBeDisabled()
  expect(save).not.toHaveAttribute('data-held')
})

test('a held button refuses a press its trigger context supplies', async () => {
  // A DialogTrigger hands its press to the button through context, not props.
  const user = userEvent.setup()
  const Trigger = ({ isDisabled }: Readonly<{ isDisabled: boolean }>) => (
    <DialogTrigger>
      <Button isDisabled={isDisabled}>Open</Button>
      <Modal>
        <Dialog aria-label="Opened">Inside</Dialog>
      </Modal>
    </DialogTrigger>
  )
  const { rerender } = render(<Trigger isDisabled={false} />)
  const open = screen.getByRole('button', { name: 'Open' })
  open.focus()
  rerender(<Trigger isDisabled />)
  expect(open).toHaveFocus()
  await user.keyboard('{Enter}')
  await user.keyboard(' ')
  await user.click(open)
  expect(screen.queryByRole('dialog')).toBeNull()
})

test('the window losing focus does not end a hold', () => {
  const { rerender } = render(<Button>Save</Button>)
  const save = screen.getByRole('button', { name: 'Save' })
  act(() => save.focus())
  rerender(<Button isDisabled>Save</Button>)
  const away = vi.spyOn(document, 'hasFocus').mockReturnValue(false)
  try {
    act(() => save.blur())
  } finally {
    away.mockRestore()
  }
  // Still held: back in the window, focus returns to a focusable button.
  expect(save).toBeEnabled()
  expect(save).toHaveAttribute('aria-disabled', 'true')
})

test('a selected button exposes persistent selection without toggling itself on press', async () => {
  const press = vi.fn()
  const { rerender, container } = render(
    <Button isSelected onPress={press}>
      All items
    </Button>,
  )
  const button = screen.getByRole('button', { name: 'All items', pressed: true })
  expect(button.querySelector('svg')).toHaveAttribute('aria-hidden', 'true')
  await userEvent.click(button)
  expect(press).toHaveBeenCalledTimes(1)
  expect(button).toHaveAttribute('aria-pressed', 'true')
  // Focus elsewhere, so the disabled button is not held focusable.
  const elsewhere = document.body.appendChild(document.createElement('button'))
  act(() => elsewhere.focus())
  elsewhere.remove()
  rerender(
    <Button isSelected isDisabled onPress={press}>
      All items
    </Button>,
  )
  expect(button).toBeDisabled()
  expect(button).toHaveAttribute('aria-pressed', 'true')
  rerender(<Button isSelected={false}>All items</Button>)
  expect(button).toHaveAttribute('aria-pressed', 'false')
  expect(button.querySelector('svg')).toBeNull()
  rerender(<Button>All items</Button>)
  expect(button).not.toHaveAttribute('aria-pressed')
  await expectNoAccessibilityViolations(container)
})

test('a row shows one named icon action and keeps the rest behind a labelled overflow', async () => {
  const edit = vi.fn()
  const remove = vi.fn()
  const user = userEvent.setup()
  // Compact density: the primary is the icon alone, with the verb as tooltip.
  localStorage.setItem(storageKey, JSON.stringify({ density: 'compact', theme: 'system' }))
  const { container } = render(
    <AppearanceProvider>
      <RowActions
        more={{
          actions: [
            { icon: 'remove', id: 'remove', label: 'Remove', onAction: remove, tone: 'critical' },
          ],
          label: 'More actions for Web',
          tooltip: 'More actions',
        }}
        primary={{
          accessibleLabel: 'Edit Web',
          icon: 'edit',
          id: 'edit',
          label: 'Edit',
          onAction: edit,
        }}
      />
    </AppearanceProvider>,
  )
  localStorage.removeItem(storageKey)
  expect(screen.getByRole('button', { name: 'Edit Web' })).not.toHaveTextContent('Edit')

  // Named for the row, shown as the verb on keyboard focus.
  await user.tab()
  expect(screen.getByRole('button', { name: 'Edit Web' })).toHaveFocus()
  expect(await screen.findByRole('tooltip')).toHaveTextContent('Edit')
  await user.keyboard('{Enter}')
  expect(edit).toHaveBeenCalledOnce()

  await user.tab()
  await user.keyboard('{Enter}')
  const item = await screen.findByRole('menuitem', { name: 'Remove' })
  expect(item.querySelector('svg')).not.toBeNull()
  expect(item.className).toContain('text-status-critical')
  await expectNoAccessibilityViolations(container)
  await user.keyboard('{Enter}')
  expect(remove).toHaveBeenCalledOnce()
})

const editWeb = {
  accessibleLabel: 'Edit Web',
  icon: 'edit',
  id: 'edit',
  label: 'Edit',
  onAction: () => {},
} as const

test('with comfortable density and room, the primary action shows its verb beside the icon', () => {
  render(<RowActions primary={editWeb} />)

  expect(screen.getByRole('button', { name: 'Edit Web' })).toHaveTextContent('Edit')
})

test('a window under 80rem or a phone card keeps the primary action to its icon', () => {
  setMedia({ [wideDataQuery]: true })
  const { unmount } = render(<RowActions primary={editWeb} />)
  expect(screen.getByRole('button', { name: 'Edit Web' })).not.toHaveTextContent('Edit')
  unmount()
  setMedia({ [wideDataQuery]: false })

  render(
    <RowActionsInCard.Provider value>
      <RowActions primary={editWeb} />
    </RowActionsInCard.Provider>,
  )
  expect(screen.getByRole('button', { name: 'Edit Web' })).not.toHaveTextContent('Edit')
})
