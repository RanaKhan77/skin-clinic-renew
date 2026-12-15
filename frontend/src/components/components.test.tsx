import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { initials } from '../lib/format'
import { visibleMenu } from './layout/menu'
import { Button } from './ui/Button'
import { EmptyState, ErrorState, LoadingState } from './ui/States'
import { TextField } from './ui/TextField'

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
})
