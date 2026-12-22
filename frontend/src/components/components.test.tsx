import { useState } from 'react'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { GalleryPage } from '../features/dev/GalleryPage'
import { initials } from '../lib/format'
import { visibleMenu } from './layout/menu'
import { Button } from './ui/Button'
import { Dialog } from './ui/Dialog'
import { PanelCancel, SidePanel } from './ui/SidePanel'
import { CheckGrid } from './ui/CheckGrid'
import { ChipGroup } from './ui/ChipGroup'
import { JourneyCard } from './ui/JourneyCard'
import { LineGrid } from './ui/LineGrid'
import { MoneyText } from './ui/MoneyText'
import { TotalsPanel } from './ui/TotalsPanel'
import { DayGrid, type DayGridCell } from './ui/DayGrid'
import { FilterBar } from './ui/FilterBar'
import { FollowUpMark } from './ui/FollowUpMark'
import { Tabs } from './ui/Tabs'
import { Note } from './ui/Misc'
import { MoneyInput } from './ui/MoneyInput'
import { TotalsBox } from './ui/TotalsBox'
import { NoteField } from './ui/NoteField'
import { PrintActions } from './ui/PrintActions'
import { PrintMark } from './ui/PrintMark'
import { PrintSheet } from './ui/PrintSheet'
import { QuestionField } from './ui/QuestionField'
import { NO_ANSWER, type QuestionDefinition } from './ui/questionTypes'
import { VersionList } from './ui/VersionList'
import { ProgressBar } from './ui/ProgressBar'
import { EmptyState, ErrorState, LoadingState } from './ui/States'
import { StatCard } from './ui/StatCard'
import { TextField } from './ui/TextField'
import { Timeline } from './ui/Timeline'

// The gallery shows the bell's list, whose lines link to records: it needs a router.
const renderGallery = () =>
  render(
    <MemoryRouter>
      <GalleryPage />
    </MemoryRouter>,
  )

describe('shared components', () => {
  it('busy button blocks a second click', async () => {
    const onClick = vi.fn()
    render(
      <Button busy onClick={onClick}>
        Save
      </Button>,
    )
    const button = screen.getByRole('button', { name: 'Save' })
    expect(button).toBeDisabled()
    expect(button).toHaveAttribute('aria-busy', 'true')
    await userEvent.click(button)
    expect(onClick).not.toHaveBeenCalled()
  })

  it('text field ties label, hint and error to the input', () => {
    render(<TextField label="Mobile" hint="10 digits" error="Enter 10 digits" required />)
    const input = screen.getByLabelText(/Mobile/)
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(input).toHaveAttribute('aria-required', 'true')
    expect(input).toHaveAccessibleDescription('10 digits Enter 10 digits')
  })

  it('loading, empty and error states', async () => {
    const onRetry = vi.fn()
    render(
      <>
        <LoadingState />
        <EmptyState title="No records yet" />
        <ErrorState message="Cannot reach the server." onRetry={onRetry} />
      </>,
    )
    expect(screen.getByRole('status')).toHaveTextContent('Loading')
    expect(screen.getByText('No records yet')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalled()
  })

  it('menu shows only permitted and, outside development, no development entries', () => {
    const none = () => false
    expect(visibleMenu(none, false).flatMap((g) => g.items.map((i) => i.label))).toEqual(['Home'])
    expect(visibleMenu(none, true).flatMap((g) => g.items.map((i) => i.label))).toContain('UI gallery')
  })

  it('initials ignore a title', () => {
    expect(initials('Dr. Test Person')).toBe('TP')
    expect(initials('Single')).toBe('S')
  })

  it('Setup entries follow admin.users.view and admin.branches.view', () => {
    const labels = (perms: string[]) =>
      visibleMenu((p) => perms.includes(p), false).flatMap((g) => g.items.map((i) => i.label))
    expect(labels(['admin.users.view'])).toContain('Users & roles')
    expect(labels(['admin.users.view'])).not.toContain('Branches & locations')
    expect(labels(['admin.branches.view'])).toContain('Branches & locations')
    expect(labels(['admin.branches.view'])).not.toContain('Users & roles')
    expect(visibleMenu((p) => p === 'admin.users.view', false).find((g) => g.items.some((i) => i.label === 'Users & roles'))?.title).toBe('Setup')
  })
})

describe('gallery: components added in F-02', () => {
  it('shows the data table, filter bar, checkbox, select and dialog', () => {
    renderGallery()
    for (const title of [
      'Data table',
      'Filter bar',
      'Checkbox and select',
      'Dialog',
      'Notification list and count',
      'Values before and after, detail row and pager',
    ]) {
      expect(screen.getByRole('heading', { name: title })).toBeInTheDocument()
    }
    expect(screen.getByRole('table', { name: 'Sample rows' })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Sample choice' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Sample list' })).toBeInTheDocument()
  })

  it('filter bar narrows the sample rows and marks the pressed chip', async () => {
    renderGallery()
    const table = screen.getByRole('table', { name: 'Sample rows' })
    const before = within(table).getAllByRole('row').length
    const chips = screen.getByRole('group', { name: 'Filter' })
    const inactive = within(chips).getByRole('button', { name: /Inactive/ })
    await userEvent.click(inactive)
    expect(inactive).toHaveAttribute('aria-pressed', 'true')
    expect(within(table).getAllByRole('row').length).toBeLessThan(before)
    await userEvent.click(within(chips).getByRole('button', { name: /All/ }))
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search samples' }), 'zzz-nothing')
    expect(screen.getByText('Nothing matches')).toBeInTheDocument()
  })

  it('dialog opens with focus inside, closes on Escape and returns focus', async () => {
    renderGallery()
    const open = screen.getByRole('button', { name: 'Open a dialog' })
    await userEvent.click(open)
    const dialog = screen.getByRole('dialog', { name: 'Sample dialog' })
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(dialog.contains(document.activeElement)).toBe(true)
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(open).toHaveFocus()
  })
})

describe('gallery: components added in Verify repair R5', () => {
  it('shows the panel, banner, form text and hover row', () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Panel, banner and form text' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Welcome, Sample' })).toBeInTheDocument()
    expect(screen.getByText('Inside a panel')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Form title' })).toBeInTheDocument()
    expect(screen.getByLabelText('A field label')).toBeInTheDocument()
    const grid = screen.getByRole('table', { name: 'Sample grid' })
    expect(within(grid).getByText('Sample item').closest('tr')).toHaveClass('hover:bg-row-hover')
  })

  it('opens and closes the screen cover', async () => {
    renderGallery()
    await userEvent.click(screen.getByRole('button', { name: 'Open a screen cover' }))
    // jsdom has no showModal, so the cover is not "open" there: find it through its heading.
    const title = screen.getByRole('heading', { name: 'Sample cover', hidden: true })
    expect(title.closest('dialog')).toHaveAttribute('aria-labelledby', title.id)
    await userEvent.click(screen.getByRole('button', { name: 'Close the cover', hidden: true }))
    expect(screen.queryByRole('heading', { name: 'Sample cover', hidden: true })).not.toBeInTheDocument()
  })

  it('gallery: the notification list marks a line read, and the detail row shows the values (F-21)', async () => {
    renderGallery()
    expect(screen.getByRole('button', { name: 'Sample bell, 1 unread' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Mark read: A sample approval is waiting' }))
    expect(screen.getByRole('button', { name: 'Sample bell, 0 unread' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Mark all read' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Values' }))
    const values = screen.getByRole('table', { name: 'Sample values' })
    expect(within(values).getByText('Old sample')).toBeInTheDocument()
    expect(screen.getByText('Page 1 of 3 · 120 entries')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(screen.getByText('Page 2 of 3 · 120 entries')).toBeInTheDocument()
  })
})

describe('gallery: components added in F-03', () => {
  it('shows the setting rows, the switch and the tabs', async () => {
    render(
      <MemoryRouter>
        <GalleryPage />
      </MemoryRouter>,
    )
    for (const title of ['Setting rows', 'Switch and tabs']) {
      expect(screen.getByRole('heading', { name: title })).toBeInTheDocument()
    }
    const sw = screen.getByRole('switch', { name: 'Sample switch' })
    expect(sw).not.toBeChecked()
    await userEvent.click(sw)
    expect(sw).toBeChecked()
    expect(screen.getByRole('switch', { name: 'Disabled switch' })).toBeDisabled()
    const tabs = screen.getByRole('navigation', { name: 'Sample tabs' })
    expect(within(tabs).getByRole('link', { name: 'First tab' })).toHaveAttribute('aria-current', 'page')
    expect(within(tabs).getByRole('link', { name: 'Second tab' })).not.toHaveAttribute('aria-current')
    expect(screen.getByText('Later stage')).toBeInTheDocument()
    expect(screen.getByText('Set by the server installation')).toBeInTheDocument()
  })
})

describe('gallery: components added in F-04', () => {
  it('shows the side list with groups, counts and the current entry', async () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Side list' })).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Sample side list' })
    expect(within(nav).getByText('First group')).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: /Sample list one\s*4/ })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: /Sample list two\s*0/ })).not.toHaveAttribute('aria-current')
  })
})

describe('gallery: SubText narrow variant (F-04)', () => {
  it('shows a narrow sub-line cell without the minimum width', () => {
    renderGallery()
    const cell = screen.getByText('Narrow sub-line').parentElement as HTMLElement
    expect(cell).toHaveClass('whitespace-nowrap')
    expect(cell).not.toHaveClass('min-w-[180px]')
  })
})

describe('gallery: components added in F-06', () => {
  it('shows the print sheet on the gallery, with its paper size and a Print button', async () => {
    const print = vi.fn()
    vi.stubGlobal('print', print)
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Print sheet' })).toBeInTheDocument()
    const sheet = screen.getByRole('article', { name: 'Sample print sheet' })
    expect(sheet).toHaveAttribute('data-paper', 'A5')
    await userEvent.click(screen.getByRole('button', { name: 'Print the sample' }))
    expect(print).toHaveBeenCalledTimes(1)
    vi.unstubAllGlobals()
  })

  it('shows the print marks and actions of F-11 on the gallery', () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Print marks and actions' })).toBeInTheDocument()
    expect(screen.getByRole('note', { name: 'DUPLICATE' })).toBeInTheDocument()
    expect(screen.getByRole('note', { name: 'CANCELLED' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Print the sample bill' })).toBeInTheDocument()
  })

  it('print sheet wraps its content with a name and the paper size', () => {
    render(
      <PrintSheet label="Slip" paper="A4">
        <p>Inside the sheet</p>
      </PrintSheet>,
    )
    const sheet = screen.getByRole('article', { name: 'Slip' })
    expect(sheet).toHaveAttribute('data-paper', 'A4')
    expect(within(sheet).getByText('Inside the sheet')).toBeInTheDocument()
    expect(sheet).not.toHaveAttribute('data-page-numbers')
  })

  it('print sheet asks for page numbers only when told to (F-09-V R2)', () => {
    render(
      <PrintSheet label="Numbered" pageNumbers>
        <p>Long sheet</p>
      </PrintSheet>,
    )
    expect(screen.getByRole('article', { name: 'Numbered' })).toHaveAttribute('data-page-numbers')
  })

  it('print mark names the stamp and carries the reason of a cancelled bill (F-11-T3)', () => {
    render(
      <>
        <PrintMark kind="duplicate" />
        <PrintMark kind="cancelled">Wrong patient · 21 Dec 2026</PrintMark>
        <PrintMark kind="reopened" />
      </>,
    )
    expect(screen.getByRole('note', { name: 'DUPLICATE' })).toHaveAttribute('data-print-mark', 'duplicate')
    const cancelled = screen.getByRole('note', { name: 'CANCELLED' })
    expect(within(cancelled).getByText('Wrong patient · 21 Dec 2026')).toBeInTheDocument()
    expect(screen.getByRole('note', { name: 'REOPENED' })).toBeInTheDocument()
  })

  it('print actions ask for a print or a download and block a second click while one runs (F-11-T3)', async () => {
    const onPrint = vi.fn()
    const { rerender } = render(<PrintActions label="bill" onPrint={onPrint} />)
    const group = screen.getByRole('group', { name: 'Print the bill' })
    await userEvent.click(within(group).getByRole('button', { name: 'Print' }))
    await userEvent.click(within(group).getByRole('button', { name: 'Download' }))
    expect(onPrint.mock.calls).toEqual([['print'], ['download']])
    rerender(<PrintActions label="bill" onPrint={onPrint} busy="print" />)
    expect(screen.getByRole('button', { name: 'Print' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Download' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Download' }))
    expect(onPrint).toHaveBeenCalledTimes(2)
  })

  it('a filter chip without a count shows only its label', () => {
    render(
      <FilterBar
        searchLabel="Search samples"
        search=""
        onSearch={() => undefined}
        chips={[
          { value: 'all', label: 'All', count: 12 },
          { value: 'new', label: 'New this month' },
        ]}
        filter="all"
        onFilter={() => undefined}
        shown={12}
        unit={['sample', 'samples']}
      />,
    )
    expect(screen.getByRole('button', { name: 'All 12' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'New this month' })).toBeInTheDocument()
  })
})

describe('gallery: labelled values, amounts and the summary box (F-06)', () => {
  it('shows labelled values, amount rows, a summary box and a labelled note', () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Labelled values, amounts and summary box' })).toBeInTheDocument()
    const values = screen.getByRole('group', { name: 'Sample summary' })
    expect(within(values).getByText('Sample label')).toBeInTheDocument()
    expect(within(values).getByText('Sample value')).toBeInTheDocument()
    // An empty value reads as a dash, never as a blank.
    expect(within(values).getByText('Empty value').nextElementSibling).toHaveTextContent('—')
    expect(within(values).getByText('Sample charge').nextElementSibling).toHaveTextContent('₹ 500.00')
    expect(screen.getByRole('group', { name: 'Sample labelled note' })).toHaveTextContent('A note that names its group')
  })

  it('a note with a label is a named group; without one it is a plain note', () => {
    render(
      <>
        <Note label="Named note">With a name</Note>
        <Note tone="info">Without a name</Note>
      </>,
    )
    expect(screen.getByRole('group', { name: 'Named note' })).toHaveTextContent('With a name')
    expect(screen.getAllByRole('group')).toHaveLength(1)
  })
})

// F-08-T4: the day grid (one column per doctor, time rows, keyboard movement).
describe('DayGrid (F-08-T4)', () => {
  const ROWS = [
    { key: '09:00', label: '09:00' },
    { key: '09:15', label: '09:15' },
    { key: '09:30', label: '09:30' },
  ]
  const COLUMNS = [
    { key: 1, title: 'Dr. First' },
    { key: 2, title: 'Dr. Second' },
  ]
  // Dr. Second does not work at 09:15 (no cell there); 09:30 of Dr. First has passed.
  const cellsOf = (select: (what: string) => void) => (row: { key: string }, column: { key: string | number }): DayGridCell[] => {
    const id = `${column.key}@${row.key}`
    switch (id) {
      case '1@09:00':
        return [{ key: 'a', kind: 'booked', tone: 'teal', label: 'Appointment 09:00, Scheduled', children: 'Sample Person', onSelect: () => select(id) }]
      case '1@09:15':
        return [{ key: 'f', kind: 'free', label: 'Book Dr. First at 09:15', children: '+ Book', onSelect: () => select(id) }]
      case '1@09:30':
        return [{ key: 'p', kind: 'past', label: '09:30 has passed' }]
      case '2@09:00':
        return [{ key: 'b', kind: 'blocked', label: '09:00 blocked: Leave', children: 'Leave' }]
      case '2@09:30':
        return [
          { key: 'x', kind: 'booked', tone: 'amber', label: 'Appointment 09:30, Arrived', children: 'First stacked', onSelect: () => select(`${id}-x`) },
          { key: 'y', kind: 'booked', tone: 'rose', label: 'Appointment 09:30, Missed', children: 'Second stacked', onSelect: () => select(`${id}-y`) },
        ]
      default:
        return []
    }
  }
  const renderGrid = (select = vi.fn()) => {
    render(<DayGrid label="Sample day" columns={COLUMNS} rows={ROWS} cells={cellsOf(select)} />)
    return select
  }

  it('is a named grid with a header per doctor and a header per time', () => {
    renderGrid()
    const grid = screen.getByRole('grid', { name: 'Sample day' })
    expect(within(grid).getByRole('columnheader', { name: 'Dr. First' })).toBeInTheDocument()
    expect(within(grid).getByRole('columnheader', { name: 'Dr. Second' })).toBeInTheDocument()
    expect(within(grid).getByRole('rowheader', { name: '09:15' })).toBeInTheDocument()
  })

  it('shows free, booked, blocked and past cells; only free and booked cells are buttons', () => {
    renderGrid()
    expect(screen.getByRole('button', { name: 'Book Dr. First at 09:15' })).toHaveTextContent('+ Book')
    expect(screen.getByRole('button', { name: 'Appointment 09:00, Scheduled' })).toHaveTextContent('Sample Person')
    expect(screen.getByRole('button', { name: 'Appointment 09:30, Arrived' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Appointment 09:30, Missed' })).toBeInTheDocument()
    expect(screen.getByLabelText('09:00 blocked: Leave')).toHaveTextContent('Leave')
    expect(screen.getByLabelText('09:30 has passed')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '09:30 has passed' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /blocked/ })).not.toBeInTheDocument()
  })

  it('opens a cell with a click and with Enter', async () => {
    const select = renderGrid()
    await userEvent.click(screen.getByRole('button', { name: 'Book Dr. First at 09:15' }))
    expect(select).toHaveBeenLastCalledWith('1@09:15')
    screen.getByRole('button', { name: 'Appointment 09:00, Scheduled' }).focus()
    await userEvent.keyboard('{Enter}')
    expect(select).toHaveBeenLastCalledWith('1@09:00')
  })

  it('keeps one tab stop and moves between cells with the arrow keys, skipping blank and past cells', async () => {
    renderGrid()
    const first = screen.getByRole('button', { name: 'Appointment 09:00, Scheduled' })
    expect(screen.getAllByRole('button').filter((b) => b.getAttribute('tabindex') === '0')).toEqual([first])
    first.focus()
    await userEvent.keyboard('{ArrowDown}')
    expect(screen.getByRole('button', { name: 'Book Dr. First at 09:15' })).toHaveFocus()
    // Below 09:15 of Dr. First is a past cell: nothing to move to, focus stays.
    await userEvent.keyboard('{ArrowDown}')
    expect(screen.getByRole('button', { name: 'Book Dr. First at 09:15' })).toHaveFocus()
    // Dr. Second has no cell at 09:15: the nearest cell of the next column is 09:30.
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('button', { name: 'Appointment 09:30, Arrived' })).toHaveFocus()
    await userEvent.keyboard('{ArrowUp}')
    expect(screen.getByRole('button', { name: 'Appointment 09:30, Arrived' })).toHaveFocus()
    await userEvent.keyboard('{ArrowLeft}')
    expect(screen.getByRole('button', { name: 'Book Dr. First at 09:15' })).toHaveFocus()
    // The tab stop follows the focus.
    expect(screen.getAllByRole('button').filter((b) => b.getAttribute('tabindex') === '0')).toEqual([
      screen.getByRole('button', { name: 'Book Dr. First at 09:15' }),
    ])
  })

  it('moves to the other cells of a stacked slot with Tab, and Left leaves it', async () => {
    renderGrid()
    screen.getByRole('button', { name: 'Appointment 09:30, Arrived' }).focus()
    await userEvent.tab()
    expect(screen.getByRole('button', { name: 'Appointment 09:30, Missed' })).toHaveFocus()
    await userEvent.keyboard('{ArrowLeft}')
    expect(screen.getByRole('button', { name: 'Book Dr. First at 09:15' })).toHaveFocus()
  })
})

describe('gallery: the day grid (F-08-T4)', () => {
  it('shows the day grid with its free, booked, blocked and past cells', () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Day grid' })).toBeInTheDocument()
    const grid = screen.getByRole('grid', { name: 'Sample day' })
    expect(within(grid).getByRole('button', { name: 'Book Dr. Sample at 09:15' })).toBeInTheDocument()
    expect(within(grid).getByRole('button', { name: /^Appointment 09:00, Scheduled/ })).toBeInTheDocument()
    expect(within(grid).getByLabelText(/blocked/)).toBeInTheDocument()
  })
})

describe('shared components added in F-10 (ProgressBar, JourneyCard, Timeline)', () => {
  it('the progress bar is a progressbar with its value, its maximum and a text label', () => {
    render(<ProgressBar name="Acne progress" value={3} max={6} label="3 of 6 sessions" />)
    const bar = screen.getByRole('progressbar', { name: 'Acne progress' })
    expect(bar).toHaveAttribute('aria-valuenow', '3')
    expect(bar).toHaveAttribute('aria-valuemin', '0')
    expect(bar).toHaveAttribute('aria-valuemax', '6')
    expect(bar).toHaveAttribute('aria-valuetext', '3 of 6 sessions')
    expect(screen.getByText('3 of 6 sessions')).toBeInTheDocument()
  })

  it('the progress bar keeps a count above the plan in its text but never overfills', () => {
    render(<ProgressBar name="Over" value={7} max={6} label="7 of 6 sessions" />)
    const bar = screen.getByRole('progressbar', { name: 'Over' })
    expect(bar).toHaveAttribute('aria-valuenow', '6')
    expect(screen.getByText('7 of 6 sessions')).toBeInTheDocument()
  })

  it('the journey card is one keyboard-focusable button that opens', async () => {
    const onOpen = vi.fn()
    render(
      <JourneyCard
        label="Open Acne journey"
        title="Acne"
        subtitle="Skin"
        status={<span>Active</span>}
        lines={['Dr. Test', 'Next 22 Dec 2026']}
        progress={<ProgressBar name="p" value={1} max={2} label="1 of 2 sessions" />}
        onOpen={onOpen}
      />,
    )
    const card = screen.getByRole('button', { name: 'Open Acne journey' })
    expect(card).toHaveTextContent('Acne')
    expect(card).toHaveTextContent('Skin')
    expect(card).toHaveTextContent('Next 22 Dec 2026')
    card.focus()
    await userEvent.keyboard('{Enter}')
    expect(onOpen).toHaveBeenCalledTimes(1)
  })

  it('the journey card describes its status, progress and lines to screen readers (review #67 F2)', () => {
    render(
      <JourneyCard
        label="Open Acne journey"
        title="Acne"
        status={<span>Active</span>}
        lines={['Dr. Test', 'Next 22 Dec 2026']}
        progress={<ProgressBar name="p" value={1} max={2} label="1 of 2 sessions" />}
        onOpen={() => {}}
      />,
    )
    const card = screen.getByRole('button', { name: 'Open Acne journey' })
    expect(card).toHaveAccessibleDescription(/Active.*1 of 2 sessions.*Dr\. Test.*Next 22 Dec 2026/)
  })

  it('the journey card marks the selected one', () => {
    render(<JourneyCard label="Open one" title="One" status={<span>Active</span>} selected onOpen={() => {}} />)
    expect(screen.getByRole('button', { name: 'Open one' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('the timeline is an ordered list with a time and a label per item', () => {
    render(
      <Timeline
        label="Sample timeline"
        items={[
          { key: 1, time: '12 Dec 2026', label: 'Completed', detail: 'Test Admin' },
          { key: 2, time: '05 Nov 2026', label: 'Journey started' },
        ]}
      />,
    )
    const list = screen.getByRole('list', { name: 'Sample timeline' })
    expect(list.tagName).toBe('OL')
    const items = within(list).getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent('12 Dec 2026')
    expect(items[0]).toHaveTextContent('Completed')
    expect(items[0]).toHaveTextContent('Test Admin')
  })

  it('the gallery shows all three', async () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Journey card, progress bar and timeline' })).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'Sample progress' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open sample journey' })).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Sample journey timeline' })).toBeInTheDocument()
  })
})

describe('shared components added in F-07 (CheckGrid, QuestionField, VersionList)', () => {
  const OPTIONS = [
    { id: 1, label: 'Test Acne' },
    { id: 2, label: 'Test Pigmentation' },
    { id: 3, label: 'Test Old Concern', inactive: true },
  ]

  it('the check grid is a named group of checkboxes and reports the chosen ids', async () => {
    const onChange = vi.fn()
    render(<CheckGrid legend="Other concerns" options={OPTIONS} selected={[2]} onChange={onChange} />)
    const group = screen.getByRole('group', { name: 'Other concerns' })
    expect(within(group).getAllByRole('checkbox')).toHaveLength(3)
    expect(within(group).getByRole('checkbox', { name: 'Test Pigmentation' })).toBeChecked()
    await userEvent.click(within(group).getByRole('checkbox', { name: 'Test Acne' }))
    expect(onChange).toHaveBeenLastCalledWith([2, 1])
    await userEvent.click(within(group).getByRole('checkbox', { name: 'Test Pigmentation' }))
    expect(onChange).toHaveBeenLastCalledWith([])
  })

  it('the check grid marks an inactive value, shows an error and can be disabled', () => {
    render(<CheckGrid legend="Areas" options={OPTIONS} selected={[3]} error="Choose from the list" disabled />)
    expect(screen.getByRole('checkbox', { name: 'Test Old Concern (inactive)' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Test Acne' })).toBeDisabled()
    expect(screen.getByRole('alert')).toHaveTextContent('Choose from the list')
    expect(screen.getByRole('group', { name: 'Areas' })).toHaveAttribute('aria-invalid', 'true')
  })

  const question = (over: Partial<QuestionDefinition>): QuestionDefinition => ({
    id: 5, text: 'Any allergies?', kind: 'free_text', required: false, is_active: true, options: [], ...over,
  })
  const CHOICES = [
    { id: 11, label: 'Test Penicillin', is_active: true },
    { id: 12, label: 'Test Latex', is_active: true },
    { id: 13, label: 'Test Dust', is_active: false },
  ]

  it('a free-text question is a labelled text box that reports what is typed', async () => {
    const onChange = vi.fn()
    render(<QuestionField question={question({ required: true })} value={NO_ANSWER} onChange={onChange} />)
    const box = screen.getByRole('textbox', { name: /Any allergies\?/ })
    expect(box).toHaveAttribute('aria-required', 'true')
    await userEvent.type(box, 'a')
    expect(onChange).toHaveBeenLastCalledWith({ text_value: 'a', yes_no: null, option_ids: [] })
  })

  it('a yes/no question is a radio group of Yes and No', async () => {
    const onChange = vi.fn()
    render(<QuestionField question={question({ kind: 'yes_no', text: 'On any medicine?' })} value={{ ...NO_ANSWER, yes_no: false }} onChange={onChange} />)
    const group = screen.getByRole('radiogroup', { name: /On any medicine\?/ })
    expect(within(group).getByRole('radio', { name: 'No' })).toBeChecked()
    await userEvent.click(within(group).getByRole('radio', { name: 'Yes' }))
    expect(onChange).toHaveBeenLastCalledWith({ text_value: '', yes_no: true, option_ids: [] })
  })

  it('a single-choice question is a radio group of its options and marks an inactive one', async () => {
    const onChange = vi.fn()
    render(<QuestionField question={question({ kind: 'single_choice', options: CHOICES })} value={{ ...NO_ANSWER, option_ids: [11] }} onChange={onChange} />)
    const group = screen.getByRole('radiogroup', { name: /Any allergies\?/ })
    expect(within(group).getByRole('radio', { name: 'Test Penicillin' })).toBeChecked()
    expect(within(group).getByRole('radio', { name: 'Test Dust (inactive)' })).toBeInTheDocument()
    await userEvent.click(within(group).getByRole('radio', { name: 'Test Latex' }))
    expect(onChange).toHaveBeenLastCalledWith({ text_value: '', yes_no: null, option_ids: [12] })
  })

  it('a multiple-choice question is a check grid, and an error and a disabled state are shown', async () => {
    const onChange = vi.fn()
    const { rerender } = render(
      <QuestionField question={question({ kind: 'multiple_choice', options: CHOICES.slice(0, 2) })} value={{ ...NO_ANSWER, option_ids: [11] }} onChange={onChange} error="Answer this question" />,
    )
    const group = screen.getByRole('group', { name: /Any allergies\?/ })
    await userEvent.click(within(group).getByRole('checkbox', { name: 'Test Latex' }))
    expect(onChange).toHaveBeenLastCalledWith({ text_value: '', yes_no: null, option_ids: [11, 12] })
    expect(screen.getByRole('alert')).toHaveTextContent('Answer this question')
    rerender(<QuestionField question={question({ kind: 'multiple_choice', options: CHOICES.slice(0, 2) })} value={NO_ANSWER} disabled />)
    expect(screen.getByRole('checkbox', { name: 'Test Latex' })).toBeDisabled()
  })

  it('the version list selects one version with a click and marks the selected one', async () => {
    const onSelect = vi.fn()
    render(
      <VersionList
        label="Versions"
        selected={2}
        onSelect={onSelect}
        items={[
          { key: 2, title: 'Version 2', sub: 'by Test Admin', badge: 'Current' },
          { key: 1, title: 'Version 1', sub: 'by Test Doctor' },
        ]}
      />,
    )
    const list = screen.getByRole('list', { name: 'Versions' })
    const buttons = within(list).getAllByRole('button')
    expect(buttons).toHaveLength(2)
    expect(buttons[0]).toHaveAttribute('aria-current', 'true')
    expect(buttons[0]).toHaveTextContent('Current')
    expect(buttons[1]).not.toHaveAttribute('aria-current')
    await userEvent.click(buttons[1]!)
    expect(onSelect).toHaveBeenCalledWith(1)
  })

  it('the gallery shows all three', () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Check grid, question field and version list' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Sample areas' })).toBeInTheDocument()
    expect(screen.getByRole('radiogroup', { name: /Sample yes or no question/ })).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Sample versions' })).toBeInTheDocument()
  })
})

// F-14-T6: the shared parts of the pharmacy screens.
describe('MoneyText, TotalsPanel and LineGrid', () => {
  it('money text shows an amount from its decimal string, and a dash for none', () => {
    render(
      <p>
        <MoneyText value="1234567.80" /> <MoneyText value={null} />
      </p>,
    )
    expect(screen.getByText('₹12,34,567.80')).toBeInTheDocument()
    expect(screen.getByText('—')).toBeInTheDocument()
  })

  it('the totals panel is a named group of labelled amounts with the total last', () => {
    render(
      <TotalsPanel
        label="Invoice totals"
        lines={[
          { label: 'Taxable', value: '190.00' },
          { label: 'IGST', value: '22.80', note: '12%' },
          { label: 'Round-off', value: '0.20' },
        ]}
        total={{ label: 'Total', value: '213.00' }}
      />,
    )
    const group = screen.getByRole('group', { name: 'Invoice totals' })
    expect(within(group).getByText('Taxable')).toBeInTheDocument()
    expect(within(group).getByText('₹190.00')).toBeInTheDocument()
    expect(within(group).getByText('12%')).toBeInTheDocument()
    expect(within(group).getByText('Total').closest('div')).toHaveTextContent('₹213.00')
  })

  const grid = (over: Partial<Parameters<typeof LineGrid<{ id: number; name: string }>>[0]> = {}) => (
    <LineGrid
      label="Test lines"
      columns={[{ key: 'name', header: 'Name' }, { key: 'note', header: 'Note' }]}
      rows={[{ id: 1, name: 'One' }, { id: 2, name: 'Two' }]}
      rowKey={(r) => r.id}
      cell={(r, i, column) => (column === 'name' ? <input aria-label={`Name, line ${i + 1}`} defaultValue={r.name} /> : <span>note {i + 1}</span>)}
      onAdd={() => undefined}
      onRemove={() => undefined}
      removeLabel={(i) => `Remove line ${i + 1}`}
      {...over}
    />
  )

  it('the line grid is a named table of editable rows with add and remove buttons', async () => {
    const onAdd = vi.fn()
    const onRemove = vi.fn()
    render(grid({ onAdd, onRemove }))
    const table = screen.getByRole('table', { name: 'Test lines' })
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Name', 'Note', ''])
    expect(within(table).getByLabelText('Name, line 2')).toHaveValue('Two')
    await userEvent.click(screen.getByRole('button', { name: 'Add line' }))
    expect(onAdd).toHaveBeenCalledOnce()
    await userEvent.click(screen.getByRole('button', { name: 'Remove line 2' }))
    expect(onRemove).toHaveBeenCalledWith(1)
  })

  it('the line grid keeps its minimum rows, reports the row in use and names the add button', async () => {
    const onActiveRow = vi.fn()
    render(grid({ rows: [{ id: 1, name: 'One' }], onActiveRow, addLabel: 'Add item' }))
    expect(screen.getByRole('button', { name: 'Remove line 1' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Add item' })).toBeInTheDocument()
    await userEvent.click(screen.getByLabelText('Name, line 1'))
    expect(onActiveRow).toHaveBeenCalledWith(0)
  })

  it('the gallery shows the three parts', () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Line grid, totals panel and money text' })).toBeInTheDocument()
    expect(screen.getByRole('table', { name: 'Sample invoice lines' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Sample invoice totals' })).toBeInTheDocument()
  })

  it('the menu has a Pharmacy group with Purchases, Stock and Suppliers for pharmacy.view', () => {
    const groups = visibleMenu((p) => p === 'pharmacy.view', false)
    const pharmacy = groups.find((g) => g.title === 'Pharmacy')
    expect(pharmacy?.items.map((i) => [i.label, i.to])).toEqual([
      ['Purchases', '/pharmacy/purchases'],
      ['Stock', '/pharmacy/stock'],
      ['Suppliers', '/pharmacy/suppliers'],
    ])
    expect(visibleMenu(() => false, false).some((g) => g.title === 'Pharmacy')).toBe(false)
  })
})

// F-09-T6 (PRD #78 req. 11, 15; tech spec Screens): the typed notes field, the toggle chips and the count card.
describe('consultation parts', () => {
  const OPTIONS = [
    { id: 1, label: 'Test Acne' },
    { id: 2, label: 'Test Melasma' },
    { id: 3, label: 'Test Old Keyword', inactive: true },
  ]

  it('chips toggle with aria-pressed and report the chosen ids', async () => {
    const onChange = vi.fn()
    render(<ChipGroup label="Diagnosis" options={OPTIONS} selected={[2]} onChange={onChange} />)
    const group = screen.getByRole('group', { name: 'Diagnosis' })
    const chips = within(group).getAllByRole('button')
    expect(chips.map((c) => c.textContent)).toEqual(['Test Acne', 'Test Melasma', 'Test Old Keyword (inactive)'])
    expect(chips[0]).toHaveAttribute('aria-pressed', 'false')
    expect(chips[1]).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(chips[0]!)
    expect(onChange).toHaveBeenLastCalledWith([2, 1])
    await userEvent.click(chips[1]!)
    expect(onChange).toHaveBeenLastCalledWith([])
  })

  it('chips are not operable when disabled', async () => {
    const onChange = vi.fn()
    render(<ChipGroup label="Investigations" options={OPTIONS} selected={[]} onChange={onChange} disabled />)
    const chip = screen.getByRole('button', { name: 'Test Acne' })
    expect(chip).toBeDisabled()
    await userEvent.click(chip)
    expect(onChange).not.toHaveBeenCalled()
  })

  const note = (over: Partial<Parameters<typeof NoteField>[0]> = {}) => (
    <NoteField
      label="Complaints"
      value="Invented complaint"
      onChange={() => {}}
      savedNumber={2}
      reviewed={false}
      dirty={false}
      onSave={() => {}}
      onReview={() => {}}
      {...over}
    />
  )

  it('the notes field shows the saved version, the reviewed mark and the earlier versions', async () => {
    const onReview = vi.fn()
    const onShow = vi.fn()
    const { rerender } = render(note({ onReview, versionCount: 1, onShowVersions: onShow }))
    const group = screen.getByRole('group', { name: 'Complaints note' })
    expect(within(group).getByRole('textbox', { name: 'Complaints' })).toHaveValue('Invented complaint')
    expect(group).toHaveTextContent('Version 2')
    expect(group).not.toHaveTextContent('Reviewed')
    expect(within(group).queryByRole('button', { name: 'Save note' })).not.toBeInTheDocument()
    await userEvent.click(within(group).getByRole('button', { name: 'Mark reviewed' }))
    expect(onReview).toHaveBeenCalledTimes(1)
    await userEvent.click(within(group).getByRole('button', { name: '1 earlier version' }))
    expect(onShow).toHaveBeenCalledTimes(1)
    rerender(note({ reviewed: true, versionCount: 3, onShowVersions: onShow }))
    expect(screen.getByRole('group', { name: 'Complaints note' })).toHaveTextContent('Version 2 · Reviewed')
    expect(screen.queryByRole('button', { name: 'Mark reviewed' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '3 earlier versions' })).toBeInTheDocument()
  })

  it('a changed draft is saved only by the explicit Save note, and can be discarded', async () => {
    const onChange = vi.fn()
    const onSave = vi.fn()
    const onDiscard = vi.fn()
    render(note({ dirty: true, onChange, onSave, onDiscard }))
    const group = screen.getByRole('group', { name: 'Complaints note' })
    expect(group).toHaveTextContent('Unsaved change')
    expect(within(group).queryByRole('button', { name: 'Mark reviewed' })).not.toBeInTheDocument()
    await userEvent.type(within(group).getByRole('textbox', { name: 'Complaints' }), '!')
    expect(onChange).toHaveBeenLastCalledWith('Invented complaint!')
    expect(onSave).not.toHaveBeenCalled()
    await userEvent.click(within(group).getByRole('button', { name: 'Save note' }))
    expect(onSave).toHaveBeenCalledTimes(1)
    await userEvent.click(within(group).getByRole('button', { name: 'Discard change' }))
    expect(onDiscard).toHaveBeenCalledTimes(1)
  })

  it('a note never saved says so, shows the refusal and keeps the place for the microphone', () => {
    render(note({ savedNumber: 0, value: '', dirty: false, error: 'Enter the note.', toolbar: <span>Microphone place</span> }))
    const group = screen.getByRole('group', { name: 'Complaints note' })
    expect(group).toHaveTextContent('Not saved yet')
    expect(within(group).getByRole('alert')).toHaveTextContent('Enter the note.')
    expect(group).toHaveTextContent('Microphone place')
    expect(within(group).queryByRole('button', { name: 'Mark reviewed' })).not.toBeInTheDocument()
  })

  it('a disabled notes field cannot be edited', () => {
    render(note({ disabled: true, dirty: true }))
    const group = screen.getByRole('group', { name: 'Complaints note' })
    expect(within(group).getByRole('textbox', { name: 'Complaints' })).toBeDisabled()
    expect(within(group).queryByRole('button', { name: 'Save note' })).not.toBeInTheDocument()
  })

  it('the count card names its label and value', () => {
    render(<StatCard label="Waiting" value={3} note="Longest 25 min" tone="amber" />)
    const card = screen.getByRole('group', { name: 'Waiting: 3' })
    expect(card).toHaveTextContent('Longest 25 min')
  })

  it('the gallery shows the notes field, the chips and the count card', () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Consultation parts' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Sample note note' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Sample chips' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Sample count: 4' })).toBeInTheDocument()
  })
})

describe('F-11-T7 shared money parts', () => {
  function Holder({ seen }: { seen: string[] }) {
    const [value, setValue] = useState('')
    return (
      <MoneyInput
        label="Amount"
        value={value}
        onChange={(v) => {
          seen.push(v)
          setValue(v)
        }}
      />
    )
  }

  it('MoneyInput keeps a decimal string with at most two places and never a number', async () => {
    const seen: string[] = []
    render(<Holder seen={seen} />)
    await userEvent.type(screen.getByLabelText('Amount'), '1,2a.345')
    expect(screen.getByLabelText('Amount')).toHaveValue('12.34')
    expect(seen.every((v) => typeof v === 'string')).toBe(true)
    expect(seen.at(-1)).toBe('12.34')
    expect(screen.getByLabelText('Amount')).toHaveAttribute('inputmode', 'decimal')
  })

  it('MoneyInput shows its error on the field', () => {
    render(<MoneyInput label="Amount" value="" onChange={() => undefined} error="Enter an amount." />)
    expect(screen.getByLabelText('Amount')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('alert')).toHaveTextContent('Enter an amount.')
  })

  it('TotalsBox shows the server amounts, the round-off only when not zero, the total and the words', () => {
    const { rerender } = render(
      <TotalsBox label="Bill totals" rows={[{ label: 'Taxable', amount: '2380.95' }, { label: 'CGST', amount: '59.52' }]} roundOff="-0.50" total="2500.00" words="Rupees Two Thousand Five Hundred Only" />,
    )
    const box = screen.getByRole('group', { name: 'Bill totals' })
    expect(box).toHaveTextContent('₹ 2,380.95')
    expect(box).toHaveTextContent('Round-off')
    expect(box).toHaveTextContent('-₹ 0.50')
    expect(box).toHaveTextContent('Total')
    expect(box).toHaveTextContent('₹ 2,500.00')
    expect(box).toHaveTextContent('Rupees Two Thousand Five Hundred Only')
    rerender(<TotalsBox label="Bill totals" rows={[]} roundOff="0.00" total="100.00" />)
    expect(screen.getByRole('group', { name: 'Bill totals' })).not.toHaveTextContent('Round-off')
  })

  it('the gallery shows MoneyInput and TotalsBox', () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Money input and totals' })).toBeInTheDocument()
  })
})

// F-16 (REQ-FUP-006): the "Follow-up" marker of an appointment or a visit that came from a follow-up, and a count on a tab.
describe('follow-up parts', () => {
  it('the marker shows only where the appointment came from a follow-up', () => {
    const { container, rerender } = render(<FollowUpMark followUpId={12} />)
    expect(screen.getByText('Follow-up')).toBeInTheDocument()
    rerender(<FollowUpMark followUpId={null} />)
    expect(container).toBeEmptyDOMElement()
    rerender(<FollowUpMark followUpId={undefined} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('a tab shows its count after its label and keeps its address', () => {
    render(
      <MemoryRouter>
        <Tabs label="Sample lists" current="a" items={[{ key: 'a', label: 'Due', count: 3, to: '/x' }, { key: 'b', label: 'Overdue', count: 0, to: '/y' }, { key: 'c', label: 'Plain', to: '/z' }]} />
      </MemoryRouter>,
    )
    expect(screen.getByRole('link', { name: 'Due 3' })).toHaveAttribute('href', '/x')
    expect(screen.getByRole('link', { name: 'Overdue 0' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Plain' })).toBeInTheDocument()
  })

  it('the menu has Follow-ups under Treatment flow for followups.view only', () => {
    const group = visibleMenu((p) => p === 'followups.view', false).find((g) => g.title === 'Treatment flow')
    expect(group?.items.map((i) => [i.label, i.to])).toEqual([['Follow-ups', '/reception/followups']])
    expect(visibleMenu((p) => p === 'followups.create', false).some((g) => g.title === 'Treatment flow')).toBe(false)
  })

  it('the gallery shows the marker and a tab with a count', () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Follow-up marker and tab count' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Counted tab 4' })).toBeInTheDocument()
    expect(screen.getAllByText('Follow-up').length).toBeGreaterThan(0)
  })
})

// SidePanel (#108): the add and edit form window that opens from the right.
describe('SidePanel', () => {
  function Harness({ dirty = false, fields = true, onClosed }: { dirty?: boolean; fields?: boolean; onClosed?: () => void }) {
    const [open, setOpen] = useState(false)
    return (
      <>
        <button onClick={() => setOpen(true)}>Open the panel</button>
        {open ? (
          <SidePanel
            title="Edit sample"
            dirty={dirty}
            onClose={() => {
              setOpen(false)
              onClosed?.()
            }}
            footer={
              <>
                <Button>Cancel</Button>
                <Button variant="primary">Save</Button>
              </>
            }
          >
            {fields ? <TextField label="First field" /> : <p>Nothing to type</p>}
            <TextField label="Second field" />
          </SidePanel>
        ) : null}
      </>
    )
  }
  const openIt = async () => {
    const opener = screen.getByRole('button', { name: 'Open the panel' })
    await userEvent.click(opener)
    return opener
  }

  it('is a modal dialog labelled by its title, docked to the right, full width on a phone', async () => {
    render(<Harness />)
    await openIt()
    const panel = screen.getByRole('dialog', { name: 'Edit sample' })
    expect(panel).toHaveAttribute('aria-modal', 'true')
    expect(panel).toHaveAttribute('data-side-panel', 'right')
    expect(panel).toHaveClass('w-full')
    expect(panel.querySelector('[data-panel-body]')).toHaveClass('overflow-y-auto')
    expect(panel.querySelector('[data-panel-foot]')).toHaveTextContent('Save')
  })

  it('takes focus on its first field, else on its main button', async () => {
    const { unmount } = render(<Harness />)
    await openIt()
    expect(screen.getByLabelText('First field')).toHaveFocus()
    unmount()
    render(<Harness fields={false} />)
    await openIt()
    // The second field is still a field; focus goes to the first field of the body.
    expect(screen.getByLabelText('Second field')).toHaveFocus()
  })

  it('takes focus on its main button when the body has no field', async () => {
    function Bare() {
      return (
        <SidePanel title="Bare" onClose={() => {}} footer={<Button variant="primary">Save</Button>}>
          <p>Only text</p>
        </SidePanel>
      )
    }
    render(<Bare />)
    expect(screen.getByRole('button', { name: 'Save' })).toHaveFocus()
  })

  it('keeps Tab inside, both ways', async () => {
    render(<Harness />)
    await openIt()
    const panel = screen.getByRole('dialog', { name: 'Edit sample' })
    const save = screen.getByRole('button', { name: 'Save' })
    save.focus()
    await userEvent.tab()
    expect(panel.contains(document.activeElement)).toBe(true)
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Close' }))
    await userEvent.tab({ shift: true })
    expect(save).toHaveFocus()
  })

  it('closes on Escape and returns focus to the opener', async () => {
    render(<Harness />)
    const opener = await openIt()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(opener).toHaveFocus()
  })

  it('closes with the Close button and returns focus to the opener', async () => {
    render(<Harness />)
    const opener = await openIt()
    await userEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(opener).toHaveFocus()
  })

  it('asks nothing when the form has no unsaved changes', async () => {
    const onClosed = vi.fn()
    render(<Harness onClosed={onClosed} />)
    await openIt()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Discard the changes?' })).not.toBeInTheDocument()
    expect(onClosed).toHaveBeenCalledTimes(1)
  })

  it('asks "Discard the changes?" when the form is dirty, on Escape and on Close', async () => {
    const onClosed = vi.fn()
    render(<Harness dirty onClosed={onClosed} />)
    const opener = await openIt()
    await userEvent.keyboard('{Escape}')
    const ask = screen.getByRole('dialog', { name: 'Discard the changes?' })
    expect(ask).toHaveAttribute('aria-modal', 'true')
    expect(onClosed).not.toHaveBeenCalled()
    // Keep editing: the question goes, the panel stays open and keeps focus inside.
    await userEvent.click(within(ask).getByRole('button', { name: 'Keep editing' }))
    expect(screen.queryByRole('dialog', { name: 'Discard the changes?' })).not.toBeInTheDocument()
    const panel = screen.getByRole('dialog', { name: 'Edit sample' })
    expect(panel.contains(document.activeElement)).toBe(true)
    expect(onClosed).not.toHaveBeenCalled()
    // Close asks the same; Discard closes the panel and returns focus to the opener.
    await userEvent.click(screen.getByRole('button', { name: 'Close' }))
    await userEvent.click(within(screen.getByRole('dialog', { name: 'Discard the changes?' })).getByRole('button', { name: 'Discard' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(onClosed).toHaveBeenCalledTimes(1)
    expect(opener).toHaveFocus()
  })

  it('without a dirty prop it notices typing itself, and an explicit false still wins', async () => {
    const onClose = vi.fn()
    const { rerender } = render(
      <SidePanel title="Auto" onClose={onClose}>
        <TextField label="Typed field" />
      </SidePanel>,
    )
    await userEvent.keyboard('{Escape}')
    expect(onClose).toHaveBeenCalledTimes(1)
    rerender(
      <SidePanel title="Auto" onClose={onClose}>
        <TextField label="Typed field" />
      </SidePanel>,
    )
    await userEvent.type(screen.getByLabelText('Typed field'), 'x')
    await userEvent.keyboard('{Escape}')
    expect(screen.getByRole('dialog', { name: 'Discard the changes?' })).toBeInTheDocument()
    expect(onClose).toHaveBeenCalledTimes(1)
    rerender(
      <SidePanel title="Auto" dirty={false} onClose={onClose}>
        <TextField label="Typed field" />
      </SidePanel>,
    )
    await userEvent.keyboard('{Escape}')
    await userEvent.keyboard('{Escape}')
    expect(onClose).toHaveBeenCalledTimes(2)
  })

  it('Escape on the question keeps the panel open', async () => {
    const onClosed = vi.fn()
    render(<Harness dirty onClosed={onClosed} />)
    await openIt()
    await userEvent.keyboard('{Escape}')
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Discard the changes?' })).not.toBeInTheDocument()
    expect(screen.getByRole('dialog', { name: 'Edit sample' })).toBeInTheDocument()
    expect(onClosed).not.toHaveBeenCalled()
  })

  it('is in the gallery and opens from there', async () => {
    renderGallery()
    expect(screen.getByRole('heading', { name: 'Side panel' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Open a side panel' }))
    expect(screen.getByRole('dialog', { name: 'Sample side panel' })).toHaveAttribute('data-side-panel', 'right')
  })
})

describe('SidePanel: Cancel, nested windows, saved marks and hand-off', () => {
  function Form({ dirty, onClose }: { dirty?: boolean; onClose: () => void }) {
    return (
      <SidePanel title="Edit thing" dirty={dirty} onClose={onClose} footer={<><PanelCancel>Cancel</PanelCancel><Button variant="primary">Save</Button></>}>
        <TextField label="Thing" />
      </SidePanel>
    )
  }

  it('the footer Cancel closes a clean panel at once', async () => {
    const onClose = vi.fn()
    render(<Form onClose={onClose} />)
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onClose).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('dialog', { name: 'Discard the changes?' })).not.toBeInTheDocument()
  })

  it('the footer Cancel on a dirty panel asks; Keep editing keeps it, Discard closes it', async () => {
    const onClose = vi.fn()
    render(<Form dirty onClose={onClose} />)
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    const ask = screen.getByRole('dialog', { name: 'Discard the changes?' })
    expect(onClose).not.toHaveBeenCalled()
    await userEvent.click(within(ask).getByRole('button', { name: 'Keep editing' }))
    expect(onClose).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    await userEvent.click(within(screen.getByRole('dialog', { name: 'Discard the changes?' })).getByRole('button', { name: 'Discard' }))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('typing makes the footer Cancel ask when dirty is not given', async () => {
    const onClose = vi.fn()
    render(<Form onClose={onClose} />)
    await userEvent.type(screen.getByLabelText('Thing'), 'x')
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.getByRole('dialog', { name: 'Discard the changes?' })).toBeInTheDocument()
    expect(onClose).not.toHaveBeenCalled()
  })

  it('a window opened over the panel takes Escape alone', async () => {
    const onClose = vi.fn()
    function Over() {
      const [inner, setInner] = useState(false)
      return (
        <SidePanel title="Under" dirty onClose={onClose}>
          <Button onClick={() => setInner(true)}>Open inner</Button>
          {inner ? <Dialog title="Inner window" onClose={() => setInner(false)}>text</Dialog> : null}
        </SidePanel>
      )
    }
    render(<Over />)
    await userEvent.click(screen.getByRole('button', { name: 'Open inner' }))
    expect(screen.getByRole('dialog', { name: 'Inner window' })).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Inner window' })).not.toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: 'Discard the changes?' })).not.toBeInTheDocument()
    expect(onClose).not.toHaveBeenCalled()
    expect(screen.getByRole('dialog', { name: 'Under' })).toBeInTheDocument()
  })

  it('a saved mark that moves clears the typed-changes flag', async () => {
    const onClose = vi.fn()
    const view = (mark: number) => (
      <SidePanel title="Marked" savedMark={mark} onClose={onClose}>
        <TextField label="Typed" />
      </SidePanel>
    )
    const { rerender } = render(view(1))
    await userEvent.type(screen.getByLabelText('Typed'), 'x')
    rerender(view(2))
    await userEvent.keyboard('{Escape}')
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('the full option gives the widest panel', () => {
    render(<SidePanel full title="Wide one" onClose={() => {}}>x</SidePanel>)
    expect(screen.getByRole('dialog', { name: 'Wide one' }).className).toContain('1200px')
  })

  it('a panel that replaces another at once does not slide in again', () => {
    const now = vi.spyOn(performance, 'now')
    now.mockReturnValue(1000)
    const first = render(<SidePanel title="Loading" onClose={() => {}}>wait</SidePanel>)
    expect(screen.getByRole('dialog', { name: 'Loading' }).style.animation).toBe('')
    first.rerender(<SidePanel key="form" title="Loaded" onClose={() => {}}>done</SidePanel>)
    expect(screen.getByRole('dialog', { name: 'Loaded' }).style.animation).toBe('none')
    first.unmount()
    now.mockReturnValue(5000)
    render(<SidePanel title="Later" onClose={() => {}}>x</SidePanel>)
    expect(screen.getByRole('dialog', { name: 'Later' }).style.animation).toBe('')
    now.mockRestore()
  })
})
