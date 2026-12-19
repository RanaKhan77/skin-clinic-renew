import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { visibleMenu } from '../../components/layout/menu'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-07-T5 (Master PRD F-07-T04; PRD #70 req. 1, 2, 14; REQ-ASM-003, REQ-ASM-010, BR-ASM-010, BR-ASM-011, D-27):
// Settings › Checklists: the list, the template page with its version history, the builder (add, edit, reorder
// by buttons, deactivate, options, the in-use notice) and the preview; read-only without checklists.manage.
// Invented data only.

const MANAGE = 'checklists.manage'
const SETTINGS_VIEW = 'admin.settings.view'

const opt = (id: number, key: number, label: string, over: Record<string, unknown> = {}) => ({ id, option_key: key, label, sort_order: id, is_active: true, ...over })
const question = (id: number, key: number, text: string, kind: string, over: Record<string, unknown> = {}) => ({
  id, question_key: key, text, kind, kind_label: kind, required: false, sort_order: id, is_active: true, options: [], ...over,
})
const QUESTIONS = [
  question(41, 1, 'Any known allergies?', 'single_choice', { required: true, options: [opt(71, 1, 'Test None'), opt(72, 2, 'Test Penicillin')] }),
  question(42, 2, 'Current medicines', 'free_text'),
  question(43, 3, 'Previous treatments', 'multiple_choice', { options: [] }),
  question(44, 4, 'An old question', 'yes_no', { is_active: false }),
]
const versionOut = (over: Record<string, unknown> = {}) => ({
  id: 302, number: 2, version: 5, used: false, created_at: '2026-12-15T05:00:00Z', created_by: 1, not_ready: [3], questions: QUESTIONS, ...over,
})
const TEMPLATE = { id: 9, name: 'Reception intake', use: 'reception_intake', use_label: 'Reception intake', is_active: true, version: 2 }
const DETAIL = {
  template: TEMPLATE, current: versionOut(),
  versions: [
    { id: 302, number: 2, created_at: '2026-12-15T05:00:00Z', created_by: 1, created_by_name: 'Invented Admin Tarel', used: false },
    { id: 301, number: 1, created_at: '2026-12-01T05:00:00Z', created_by: null, created_by_name: null, used: true },
  ],
}
const PAST = { template: TEMPLATE, version: versionOut({ id: 301, number: 1, version: 1, used: true, not_ready: [], questions: [QUESTIONS[0]!, question(45, 6, 'A question of version one', 'free_text')] }) }
const LIST = { items: [{ ...TEMPLATE, current_number: 2, questions: 3, not_ready: 1 }] }

const failure = (status: number, code: string, message: string, field: string | null = null) =>
  json(status, { error: { code, message, field, request_id: 'r1' } })
const signedIn = (permissions: string[]): Route => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
const never = (): Response => new Promise<Response>(() => {}) as unknown as Response

function checklistApi(permissions: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/auth/me', () => json(200, { ...ME, permissions })),
    on('GET', '/checklists', () => json(200, LIST)),
    on('GET', '/checklists/9', () => json(200, DETAIL)),
    on('GET', '/checklists/9/versions/1', () => json(200, PAST)),
  )
}

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

const questionGroup = (n: number) => screen.getByRole('group', { name: `Question ${n}` })

describe('the menu and the Settings link', () => {
  it('shows Checklists in Setup to users with checklists.manage or admin.settings.view, and to nobody else', () => {
    const labels = (can: (p: string) => boolean) => visibleMenu(can, false).flatMap((g) => g.items.map((i) => i.label))
    expect(labels((p) => p === MANAGE)).toContain('Checklists')
    expect(labels((p) => p === SETTINGS_VIEW)).toContain('Checklists')
    expect(labels(() => false)).not.toContain('Checklists')
    const setup = visibleMenu((p) => p === MANAGE, false).find((g) => g.title === 'Setup')!
    expect(setup.items.find((i) => i.label === 'Checklists')!.to).toBe('/admin/settings/checklists')
  })

  it('links to the checklists from the Registration tab of Settings', async () => {
    checklistApi([SETTINGS_VIEW], on('GET', '/admin/settings/areas', () => json(200, [{ code: 'registration', title: 'Registration', can_change: false }])), on('GET', '/admin/settings?area=registration', () => json(200, [])))
    renderApp('/admin/settings?tab=registration')
    const link = await screen.findByRole('link', { name: 'Reception intake checklist' })
    expect(link).toHaveAttribute('href', '/admin/settings/checklists')
  })
})

describe('Settings › Checklists: the list', () => {
  it('lists the templates with their use, current version, questions and what needs options', async () => {
    checklistApi([MANAGE])
    renderApp('/admin/settings/checklists')
    const table = await screen.findByRole('table', { name: 'Checklists' })
    const row = within(table).getAllByRole('row')[1]!
    expect(within(row).getByRole('link', { name: 'Reception intake' })).toHaveAttribute('href', '/admin/settings/checklists/9')
    expect(row).toHaveTextContent('Version 2')
    expect(row).toHaveTextContent('3 questions')
    expect(row).toHaveTextContent('1 question needs options')
  })

  it('says Ready for a template whose choice questions all have options', async () => {
    checklistApi([MANAGE], on('GET', '/checklists', () => json(200, { items: [{ ...LIST.items[0]!, not_ready: 0 }] })))
    renderApp('/admin/settings/checklists')
    expect(await screen.findByText('Ready to fill')).toBeInTheDocument()
  })

  it('is read-only for the manager: the list, no New checklist', async () => {
    checklistApi([SETTINGS_VIEW])
    renderApp('/admin/settings/checklists')
    await screen.findByRole('table', { name: 'Checklists' })
    expect(screen.queryByRole('button', { name: 'New checklist' })).not.toBeInTheDocument()
  })

  it('shows an empty state, with New checklist for an administrator', async () => {
    checklistApi([MANAGE], on('GET', '/checklists', () => json(200, { items: [] })))
    renderApp('/admin/settings/checklists')
    expect(await screen.findByText('No checklists yet')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'New checklist' }).length).toBeGreaterThan(0)
  })

  it('creates a checklist with one Idempotency-Key and opens it', async () => {
    const f = checklistApi(
      [MANAGE],
      on('GET', '/checklists', () => json(200, { items: [] })),
      on('POST', '/checklists', () => json(201, { template: TEMPLATE, current: versionOut({ questions: [], not_ready: [] }) })),
    )
    renderApp('/admin/settings/checklists')
    await userEvent.click((await screen.findAllByRole('button', { name: 'New checklist' }))[0]!)
    const dialog = await screen.findByRole('dialog', { name: 'New checklist' })
    await userEvent.type(within(dialog).getByLabelText(/Name/), 'Reception intake')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create checklist' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/checklists')).toHaveLength(1))
    const [call] = callsTo(f, 'POST', '/checklists')
    expect(call!.body).toEqual({ name: 'Reception intake', use: 'reception_intake' })
    expect(call!.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByRole('heading', { name: 'Reception intake' })).toBeInTheDocument()
  })

  it('shows a refusal in the New checklist dialog (a second one for the use)', async () => {
    checklistApi(
      [MANAGE],
      on('GET', '/checklists', () => json(200, { items: [] })),
      on('POST', '/checklists', () => failure(409, 'checklist_use_taken', 'This use already has a checklist.')),
    )
    renderApp('/admin/settings/checklists')
    await userEvent.click((await screen.findAllByRole('button', { name: 'New checklist' }))[0]!)
    const dialog = await screen.findByRole('dialog', { name: 'New checklist' })
    await userEvent.type(within(dialog).getByLabelText(/Name/), 'Another')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create checklist' }))
    expect(await within(dialog).findByText('This use already has a checklist.')).toBeInTheDocument()
  })

  it('shows loading and the error with a way to try again', async () => {
    let fail = true
    checklistApi([MANAGE], on('GET', '/checklists', () => (fail ? failure(500, 'server_error', 'The checklists had a problem.') : json(200, LIST))))
    renderApp('/admin/settings/checklists')
    expect(await screen.findByText('The checklists had a problem.')).toBeInTheDocument()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('table', { name: 'Checklists' })).toBeInTheDocument()
  })

  it('shows a loading state while the list loads', async () => {
    checklistApi([MANAGE], on('GET', '/checklists', () => never()))
    renderApp('/admin/settings/checklists')
    expect(await screen.findByText('Loading the checklists…')).toBeInTheDocument()
  })

  it('is closed to a user with neither right', async () => {
    checklistApi(['patients.view'])
    renderApp('/admin/settings/checklists')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
  })
})

describe('the template page and its version history', () => {
  it('shows the template, its versions newest first and the current version as the builder', async () => {
    checklistApi([MANAGE])
    renderApp('/admin/settings/checklists/9')
    expect(await screen.findByRole('heading', { name: 'Reception intake' })).toBeInTheDocument()
    const list = screen.getByRole('list', { name: 'Versions' })
    const items = within(list).getAllByRole('button')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent('Version 2')
    expect(items[0]).toHaveTextContent('Current')
    expect(items[0]).toHaveAttribute('aria-current', 'true')
    expect(items[1]).toHaveTextContent('Version 1')
    expect(items[1]).toHaveTextContent('In use')
    expect(questionGroup(1)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save checklist' })).toBeInTheDocument()
  })

  it('names who created each version and when (tech spec: created by and at)', async () => {
    checklistApi([MANAGE])
    renderApp('/admin/settings/checklists/9')
    const list = await screen.findByRole('list', { name: 'Versions' })
    const items = within(list).getAllByRole('button')
    expect(items[0]).toHaveTextContent(/Created .+ by Invented Admin Tarel/)
    expect(items[1]).toHaveTextContent(/Created /)
    expect(items[1]).not.toHaveTextContent(/ by /)
  })

  it('opens a past version read-only', async () => {
    checklistApi([MANAGE])
    renderApp('/admin/settings/checklists/9')
    const list = await screen.findByRole('list', { name: 'Versions' })
    await userEvent.click(within(list).getAllByRole('button')[1]!)
    const table = await screen.findByRole('table', { name: 'Questions of version 1' })
    expect(table).toHaveTextContent('A question of version one')
    expect(screen.queryByRole('button', { name: 'Save checklist' })).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Question text' })).not.toBeInTheDocument()
  })

  it('names the choice questions that still need options', async () => {
    checklistApi([MANAGE])
    renderApp('/admin/settings/checklists/9')
    const note = await screen.findByText(/cannot be filled until/)
    expect(note).toHaveTextContent('Previous treatments')
  })

  it('is read-only without checklists.manage: the questions in a table, no controls to change them', async () => {
    checklistApi([SETTINGS_VIEW])
    renderApp('/admin/settings/checklists/9')
    const table = await screen.findByRole('table', { name: 'Questions of version 2' })
    expect(table).toHaveTextContent('Any known allergies?')
    expect(table).toHaveTextContent('Test Penicillin')
    expect(screen.queryByRole('button', { name: 'Save checklist' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add question' })).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Question text' })).not.toBeInTheDocument()
  })

  it('shows loading, the error with a way to try again, and not found', async () => {
    let fail = true
    checklistApi([MANAGE], on('GET', '/checklists/9', () => (fail ? failure(500, 'server_error', 'The checklist had a problem.') : json(200, DETAIL))))
    renderApp('/admin/settings/checklists/9')
    expect(await screen.findByText('The checklist had a problem.')).toBeInTheDocument()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Reception intake' })).toBeInTheDocument()
  })

  it('shows a record that is not found', async () => {
    checklistApi([MANAGE], on('GET', '/checklists/9', () => failure(404, 'not_found', 'Record not found.')))
    renderApp('/admin/settings/checklists/9')
    expect(await screen.findByText('Record not found.')).toBeInTheDocument()
  })

  it('shows a loading state while the template loads', async () => {
    checklistApi([MANAGE], on('GET', '/checklists/9', () => never()))
    renderApp('/admin/settings/checklists/9')
    expect(await screen.findByText('Loading the checklist…')).toBeInTheDocument()
  })
})

describe('the builder (REQ-ASM-010, BR-ASM-011)', () => {
  it('shows each question with its text, kind, required and active, and its options for a choice question', async () => {
    checklistApi([MANAGE])
    renderApp('/admin/settings/checklists/9')
    await screen.findByRole('group', { name: 'Question 1' })
    const q1 = questionGroup(1)
    expect(within(q1).getByRole('textbox', { name: 'Question text' })).toHaveValue('Any known allergies?')
    expect(within(q1).getByLabelText('Kind')).toHaveValue('single_choice')
    expect(within(q1).getByRole('checkbox', { name: 'Required' })).toBeChecked()
    expect(within(q1).getByRole('checkbox', { name: 'Question active' })).toBeChecked()
    expect(within(q1).getAllByRole('textbox', { name: 'Option label' }).map((o) => (o as HTMLInputElement).value)).toEqual(['Test None', 'Test Penicillin'])
    expect(within(questionGroup(2)).queryByRole('textbox', { name: 'Option label' })).not.toBeInTheDocument()
    expect(within(questionGroup(4)).getByRole('checkbox', { name: 'Question active' })).not.toBeChecked()
  })

  it('says a version in use makes the next version on save', async () => {
    checklistApi([MANAGE], on('GET', '/checklists/9', () => json(200, { ...DETAIL, current: versionOut({ used: true }) })))
    renderApp('/admin/settings/checklists/9')
    expect(await screen.findByText(/This version is in use: saving creates version 3\./)).toBeInTheDocument()
  })

  it('does not show the in-use notice for a version that is not used', async () => {
    checklistApi([MANAGE])
    renderApp('/admin/settings/checklists/9')
    await screen.findByRole('group', { name: 'Question 1' })
    expect(screen.queryByText(/This version is in use/)).not.toBeInTheDocument()
  })

  it('saves the whole version in order with the counter it loaded and one Idempotency-Key, and reloads it', async () => {
    let saved = false
    const f = checklistApi(
      [MANAGE],
      on('PUT', '/checklists/9/versions/current', () => {
        saved = true
        return json(200, { version: 6, created: false, number: 2, not_ready: [] })
      }),
      on('GET', '/checklists/9', () => json(200, saved ? { ...DETAIL, current: versionOut({ version: 6, not_ready: [] }) } : DETAIL)),
    )
    renderApp('/admin/settings/checklists/9')
    const q2 = await screen.findByRole('group', { name: 'Question 2' })
    const text = within(q2).getByRole('textbox', { name: 'Question text' })
    await userEvent.clear(text)
    await userEvent.type(text, 'Medicines taken now')
    await userEvent.click(screen.getByRole('button', { name: 'Save checklist' }))
    await waitFor(() => expect(callsTo(f, 'PUT', '/checklists/9/versions/current')).toHaveLength(1))
    const [call] = callsTo(f, 'PUT', '/checklists/9/versions/current')
    expect(call!.body.version).toBe(5)
    expect(call!.body.questions).toHaveLength(4)
    expect(call!.body.questions[0]).toEqual({
      question_key: 1, text: 'Any known allergies?', kind: 'single_choice', required: true, is_active: true,
      options: [{ option_key: 1, label: 'Test None', is_active: true }, { option_key: 2, label: 'Test Penicillin', is_active: true }],
    })
    expect(call!.body.questions[1]).toEqual({ question_key: 2, text: 'Medicines taken now', kind: 'free_text', required: false, is_active: true, options: [] })
    expect(call!.body.questions[3]).toMatchObject({ question_key: 4, is_active: false })
    expect(call!.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText('Saved.')).toBeInTheDocument()
  })

  it('says a save made the next version when the version was in use', async () => {
    checklistApi(
      [MANAGE],
      on('GET', '/checklists/9', () => json(200, { ...DETAIL, current: versionOut({ used: true }) })),
      on('PUT', '/checklists/9/versions/current', () => json(200, { version: 1, created: true, number: 3, not_ready: [3] })),
    )
    renderApp('/admin/settings/checklists/9')
    await userEvent.type(within(await screen.findByRole('group', { name: 'Question 2' })).getByRole('textbox', { name: 'Question text' }), '!')
    await userEvent.click(screen.getByRole('button', { name: 'Save checklist' }))
    expect(await screen.findByText('Saved as version 3. The earlier version and its answers are unchanged.')).toBeInTheDocument()
  })

  it('adds a question with its kind, and a new one is sent without a key', async () => {
    const f = checklistApi([MANAGE], on('PUT', '/checklists/9/versions/current', () => json(200, { version: 6, created: false, number: 2, not_ready: [] })))
    renderApp('/admin/settings/checklists/9')
    await screen.findByRole('group', { name: 'Question 1' })
    await userEvent.click(screen.getByRole('button', { name: 'Add question' }))
    const added = questionGroup(5)
    await userEvent.type(within(added).getByRole('textbox', { name: 'Question text' }), 'Skin type')
    await userEvent.selectOptions(within(added).getByLabelText('Kind'), 'single_choice')
    await userEvent.click(within(added).getByRole('button', { name: 'Add option' }))
    await userEvent.type(within(added).getByRole('textbox', { name: 'Option label' }), 'Test Dry')
    await userEvent.click(screen.getByRole('button', { name: 'Save checklist' }))
    await waitFor(() => expect(callsTo(f, 'PUT', '/checklists/9/versions/current')).toHaveLength(1))
    const sent = callsTo(f, 'PUT', '/checklists/9/versions/current')[0]!.body.questions[4]
    expect(sent).toEqual({ text: 'Skin type', kind: 'single_choice', required: false, is_active: true, options: [{ label: 'Test Dry', is_active: true }] })
  })

  it('removes a question that was added and not yet saved, but only deactivates a saved one', async () => {
    checklistApi([MANAGE])
    renderApp('/admin/settings/checklists/9')
    await screen.findByRole('group', { name: 'Question 1' })
    expect(within(questionGroup(1)).queryByRole('button', { name: 'Remove question' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Add question' }))
    await userEvent.click(within(questionGroup(5)).getByRole('button', { name: 'Remove question' }))
    expect(screen.queryByRole('group', { name: 'Question 5' })).not.toBeInTheDocument()
  })

  it('reorders questions with the move buttons, which are keyboard buttons and stop at the ends', async () => {
    const f = checklistApi([MANAGE], on('PUT', '/checklists/9/versions/current', () => json(200, { version: 6, created: false, number: 2, not_ready: [] })))
    renderApp('/admin/settings/checklists/9')
    await screen.findByRole('group', { name: 'Question 1' })
    expect(within(questionGroup(1)).getByRole('button', { name: 'Move question up' })).toBeDisabled()
    expect(within(questionGroup(4)).getByRole('button', { name: 'Move question down' })).toBeDisabled()
    await userEvent.click(within(questionGroup(2)).getByRole('button', { name: 'Move question up' }))
    expect(within(questionGroup(1)).getByRole('textbox', { name: 'Question text' })).toHaveValue('Current medicines')
    expect(within(questionGroup(2)).getByRole('textbox', { name: 'Question text' })).toHaveValue('Any known allergies?')
    await userEvent.click(screen.getByRole('button', { name: 'Save checklist' }))
    await waitFor(() => expect(callsTo(f, 'PUT', '/checklists/9/versions/current')).toHaveLength(1))
    expect(callsTo(f, 'PUT', '/checklists/9/versions/current')[0]!.body.questions.map((q: { question_key: number }) => q.question_key)).toEqual([2, 1, 3, 4])
  })

  it('reorders options, edits an option and deactivates one, keeping it in the payload', async () => {
    const f = checklistApi([MANAGE], on('PUT', '/checklists/9/versions/current', () => json(200, { version: 6, created: false, number: 2, not_ready: [] })))
    renderApp('/admin/settings/checklists/9')
    await screen.findByRole('group', { name: 'Question 1' })
    const q1 = questionGroup(1)
    await userEvent.click(within(within(q1).getByRole('group', { name: 'Option 2' })).getByRole('button', { name: 'Move option up' }))
    const labels = () => within(q1).getAllByRole('textbox', { name: 'Option label' }).map((o) => (o as HTMLInputElement).value)
    expect(labels()).toEqual(['Test Penicillin', 'Test None'])
    await userEvent.click(within(within(q1).getByRole('group', { name: 'Option 2' })).getByRole('checkbox', { name: 'Option active' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save checklist' }))
    await waitFor(() => expect(callsTo(f, 'PUT', '/checklists/9/versions/current')).toHaveLength(1))
    expect(callsTo(f, 'PUT', '/checklists/9/versions/current')[0]!.body.questions[0].options).toEqual([
      { option_key: 2, label: 'Test Penicillin', is_active: true },
      { option_key: 1, label: 'Test None', is_active: false },
    ])
  })

  it('deactivates a question and marks it, keeping it in the payload (removal is deactivation)', async () => {
    const f = checklistApi([MANAGE], on('PUT', '/checklists/9/versions/current', () => json(200, { version: 6, created: false, number: 2, not_ready: [] })))
    renderApp('/admin/settings/checklists/9')
    await screen.findByRole('group', { name: 'Question 1' })
    await userEvent.click(within(questionGroup(2)).getByRole('checkbox', { name: 'Question active' }))
    expect(within(questionGroup(2)).getByText('Inactive')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Save checklist' }))
    await waitFor(() => expect(callsTo(f, 'PUT', '/checklists/9/versions/current')).toHaveLength(1))
    expect(callsTo(f, 'PUT', '/checklists/9/versions/current')[0]!.body.questions[1]).toMatchObject({ question_key: 2, is_active: false })
  })

  it('hides the options of a question changed to free text and keeps the saved ones, deactivated (removal is deactivation)', async () => {
    const f = checklistApi([MANAGE], on('PUT', '/checklists/9/versions/current', () => json(200, { version: 6, created: false, number: 2, not_ready: [] })))
    renderApp('/admin/settings/checklists/9')
    await screen.findByRole('group', { name: 'Question 1' })
    await userEvent.selectOptions(within(questionGroup(1)).getByLabelText('Kind'), 'free_text')
    expect(within(questionGroup(1)).queryByRole('textbox', { name: 'Option label' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Save checklist' }))
    await waitFor(() => expect(callsTo(f, 'PUT', '/checklists/9/versions/current')).toHaveLength(1))
    expect(callsTo(f, 'PUT', '/checklists/9/versions/current')[0]!.body.questions[0]).toMatchObject({
      kind: 'free_text',
      options: [{ option_key: 1, label: 'Test None', is_active: false }, { option_key: 2, label: 'Test Penicillin', is_active: false }],
    })
  })

  it('shows a stale copy as a refusal with a way to reload', async () => {
    checklistApi([MANAGE], on('PUT', '/checklists/9/versions/current', () => failure(409, 'stale_record', 'This record was changed by someone else. Reload and try again.')))
    renderApp('/admin/settings/checklists/9')
    await userEvent.type(within(await screen.findByRole('group', { name: 'Question 2' })).getByRole('textbox', { name: 'Question text' }), '!')
    await userEvent.click(screen.getByRole('button', { name: 'Save checklist' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('changed by someone else')
    await userEvent.click(within(alert).getByRole('button', { name: 'Reload the checklist' }))
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
  })

  it('shows another refusal of the save as it is', async () => {
    checklistApi([MANAGE], on('PUT', '/checklists/9/versions/current', () => failure(422, 'required', 'Every question needs a text.', 'questions[0].text')))
    renderApp('/admin/settings/checklists/9')
    await userEvent.type(within(await screen.findByRole('group', { name: 'Question 2' })).getByRole('textbox', { name: 'Question text' }), '!')
    await userEvent.click(screen.getByRole('button', { name: 'Save checklist' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Every question needs a text.')
  })
})

describe('the preview', () => {
  it('renders the active questions as the assessment form shows them, read-only, from the draft', async () => {
    checklistApi([MANAGE])
    renderApp('/admin/settings/checklists/9')
    await screen.findByRole('group', { name: 'Question 1' })
    await userEvent.type(within(questionGroup(2)).getByRole('textbox', { name: 'Question text' }), ' today')
    await userEvent.click(screen.getByRole('button', { name: 'Preview' }))
    const preview = await screen.findByRole('region', { name: 'Preview' })
    expect(within(preview).getByRole('radiogroup', { name: /Any known allergies\?/ })).toBeInTheDocument()
    expect(within(preview).getByRole('textbox', { name: /Current medicines today/ })).toBeDisabled()
    expect(within(preview).queryByText('An old question')).not.toBeInTheDocument()
    expect(within(preview).getAllByRole('radio')[0]).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Back to editing' }))
    expect(questionGroup(2)).toBeInTheDocument()
  })
})
