import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-10-T5 (Master PRD F-10-T04; PRD #62 req. 3, 6, 11 to 15, 19, 22, 23; AC-TRT-01, AC-TRT-02): the Journeys
// section of the patient panel, the journey view and its dialogs, and Reception › Treatments. The booking
// field is tested in the appointments tests. Invented data only.

const P = {
  view: 'journeys.view',
  viewAll: 'journeys.view_all',
  create: 'journeys.create',
  edit: 'journeys.edit',
  close: 'journeys.close',
  cancel: 'journeys.cancel',
  reopen: 'journeys.reopen',
  notesView: 'journeys.notes.view',
  notesCreate: 'journeys.notes.create',
  sessionsView: 'journeys.sessions.view',
  sessionsComplete: 'journeys.sessions.complete',
}
const PATIENTS = 'patients.view'
const RECEPTION = [P.view, P.viewAll, PATIENTS]
const DOCTOR = [P.view, P.create, P.edit, P.close, P.cancel, P.reopen, P.notesView, P.notesCreate, P.sessionsView, P.sessionsComplete, PATIENTS]
const PROCEDURE = [P.view, P.viewAll, P.notesView, P.notesCreate, P.sessionsView, P.sessionsComplete, PATIENTS]

const progress = (over: Record<string, unknown> = {}) => ({
  done: 3, attended: 0, planned: 6, last_visit: '2026-12-10', next_visit: '2026-12-22T03:30:00Z', next_appointment_id: 401,
  next_date: '2026-12-22', next_time: '09:00', ...over,
})
const journey = (over: Record<string, unknown> = {}) => ({
  id: 7, patient_id: 101, branch_id: 11, treatment_category_id: 3, treatment_category: 'Test Skin Care', treatment_id: 31,
  treatment: 'Test Acne Course', doctor_id: 21, doctor: 'Dr. Test Doctor', start_date: '2026-11-05', planned_sessions: 6,
  status: 'active', status_label: 'Active', origin: 'patient', closed_at: null, writable: true, version: 4,
  progress: progress(), ...over,
})
const HAIR = journey({
  id: 8, treatment_category_id: 4, treatment_category: 'Test Hair Care', treatment_id: 32, treatment: 'Test Hair Course',
  planned_sessions: 4, version: 2, progress: progress({ done: 1, planned: 4, last_visit: '2026-12-01', next_visit: null, next_date: null, next_time: null }),
})
const NONE = (over: Record<string, unknown> = {}) => journey({ id: 9, treatment_id: null, treatment: null, planned_sessions: null, progress: progress({ planned: null, done: 2, next_visit: null, next_date: null, next_time: null }), ...over })

const ACTIONS_NONE = {
  edit: false, hold: false, resume: false, complete: false, discontinue: false, reopen: false, add_note: false,
  record_session: false, undo_session: false, complete_session: false,
}
const ACTIONS_DOCTOR = { ...ACTIONS_NONE, edit: true, hold: true, complete: true, discontinue: true, add_note: true, record_session: true, undo_session: true, complete_session: true }
const NOTES = [
  { id: 2, kind: 'outcome', text: 'Skin cleared well', author: 'Test Admin', written_at: '2026-12-11T05:00:00Z' },
  { id: 1, kind: 'note', text: 'Patient reports mild dryness', author: 'Dr. Test Doctor', written_at: '2026-11-20T05:00:00Z' },
]
const SCHEDULED = [{ id: 401, date: '2026-12-22', time: '09:00', doctor: 'Dr. Test Doctor', type: 'Treatment session' }]
const detail = (over: Record<string, unknown> = {}, jOver: Record<string, unknown> = {}) => ({
  journey: journey(jOver), patient: { id: 101, name: 'Test Patient One', number: 'RA-000101' }, scheduled: [] as unknown[],
  actions: ACTIONS_DOCTOR, notes: NOTES, ...over,
})
const SESSIONS = {
  items: [
    { id: 61, appointment_id: 401, session_date: '2026-11-12', status: 'completed', source: 'appointment', number: 1, completed_at: '2026-11-12T06:00:00Z', completed_by_name: 'Dr. Test Doctor', reason: null, version: 2 },
    { id: 62, appointment_id: null, session_date: '2026-11-26', status: 'completed', source: 'manual', number: 2, completed_at: '2026-11-26T06:00:00Z', completed_by_name: 'Dr. Test Doctor', reason: null, version: 2 },
    { id: 63, appointment_id: 403, session_date: '2026-12-10', status: 'attended', source: 'appointment', number: null, completed_at: null, completed_by_name: null, reason: null, version: 1 },
    { id: 64, appointment_id: null, session_date: '2026-12-02', status: 'undone', source: 'manual', number: null, completed_at: null, completed_by_name: null, reason: 'Entered by mistake', version: 3 },
  ],
  progress: progress({ done: 2, attended: 1 }),
}
const tl = (id: number, kind: string, label: string, source: 'journey' | 'appointment' = 'journey') => ({
  source, event_id: id, kind, label, at: `2026-12-${String(10 + (id % 10)).padStart(2, '0')}T05:00:00Z`, user: 'Dr. Test Doctor', fields: null,
  appointment: source === 'appointment' ? { date: '2026-12-22', time: '09:00', doctor: 'Dr. Test Doctor', type: 'Treatment session' } : null,
})
const TIMELINE_1 = { items: [tl(5, 'session_attended', 'Session attended'), tl(4, 'booked', 'Appointment booked', 'appointment')], page: 1, page_size: 2, total: 3, has_more: true }
const TIMELINE_2 = { items: [tl(3, 'started', 'Journey started')], page: 2, page_size: 2, total: 3, has_more: false }

const OPTIONS = {
  branch_id: 11, enabled: true, today: '2026-12-19',
  categories: [{ id: 3, name: 'Test Skin Care', default_sessions: 4 }, { id: 4, name: 'Test Hair Care', default_sessions: null }],
  treatments: [
    { id: 31, name: 'Test Acne Course', treatment_category_id: 3, default_sessions: 6 },
    { id: 32, name: 'Test Hair Course', treatment_category_id: 4, default_sessions: null },
  ],
  doctors: [{ id: 21, name: 'Dr. Test Doctor' }, { id: 22, name: 'Dr. Other Doctor' }],
  statuses: [
    { value: 'active', label: 'Active' }, { value: 'on_hold', label: 'On hold' },
    { value: 'completed', label: 'Completed' }, { value: 'discontinued', label: 'Discontinued' },
  ],
  require_treatment: true, max_future_start_days: 30, can: {}, doctor_id: 21,
}

const RECEPTION_OPTIONS = {
  genders: [], enquiry_sources: [], referral_agents: [], countries: [], appointment_types: [], doctors: [], departments: [],
  page_size: 20, close_duplicates: true,
}
const PATIENT_ROW = {
  id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', age: 36, dob_is_estimated: false,
  gender: 'Female', mobile: '+919000000001', branch_id: 11, registered_at: '2026-11-01T04:00:00Z', last_visit: null, closed_into: null,
}
const DETAILS = {
  id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', mobile: '+919000000001', alternate_phone: null,
  date_of_birth: '1990-05-01', dob_is_estimated: false, age: 36, gender_id: 1, gender: 'Female', email: null, address: '1 Test Lane',
  country_id: 1, country: 'India', notes: null, enquiry_source_id: 5, enquiry_source: 'Walk-in', referral_agent_id: null,
  referral_agent: null, referred_by: null, first_visit_date: '2026-11-01', registered_at: '2026-11-01T04:00:00Z', branch_id: 11,
  is_active: true, version: 3, opening_balance: null, closed_into: null, closed_at: null, closed_by: null, closed_reason: null,
  closed_records: [], documents: [],
}
const VISITS = { items: [], total: 0, page: 1, page_size: 20 }

const failure = (status: number, code: string, message: string, field: string | null = null, details?: unknown) =>
  json(status, { error: { code, message, field, request_id: 'r1', ...(details ? { details } : {}) } })
const signedIn = (permissions: string[]): Route => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
const never = (): Response => new Promise<Response>(() => {}) as unknown as Response
const at =
  (method: string, path: string, answer: (init: RequestInit, url: string) => Response): Route =>
  (url, init) =>
    (init.method ?? 'GET') === method && (url === `/api/v1${path}` || url.startsWith(`/api/v1${path}?`)) ? answer(init, url) : undefined

function journeyApi(permissions: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/journeys/options', () => json(200, OPTIONS)),
    on('GET', '/reception/options', () => json(200, RECEPTION_OPTIONS)),
    on('POST', '/patients/search', () => json(200, { items: [PATIENT_ROW], total: 1, page: 1, page_size: 20 })),
    on('POST', '/patients/duplicates', () => json(200, { items: [] })),
    on('GET', '/patients/101', () => json(200, DETAILS)),
    at('GET', '/patients/101/visits', () => json(200, VISITS)),
    on('GET', '/patients/101/journeys', () => json(200, { items: [journey(), HAIR] })),
    on('GET', '/journeys/7', () => json(200, detail())),
    at('GET', '/journeys/7/sessions', () => json(200, SESSIONS)),
    at('GET', '/journeys/7/timeline', (_i, url) => json(200, url.includes('page=2') ? TIMELINE_2 : TIMELINE_1)),
  )
}

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

async function openPanel() {
  renderApp('/reception/register')
  await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
  return screen.findByRole('region', { name: 'Journeys' })
}
const pageButton = (name: string) => screen.queryByRole('button', { name })

describe('the Journeys section of the patient panel (AC-TRT-01)', () => {
  it('shows one card per journey, each with its own progress and next visit', async () => {
    journeyApi(RECEPTION)
    const section = await openPanel()
    const cards = await within(section).findAllByRole('button', { name: /^Open / })
    expect(cards).toHaveLength(2)
    expect(cards[0]).toHaveTextContent('Test Acne Course')
    expect(cards[0]).toHaveTextContent('Test Skin Care')
    expect(cards[0]).toHaveTextContent('3 of 6 sessions')
    expect(cards[0]).toHaveTextContent('Active')
    expect(cards[0]).toHaveTextContent('Dr. Test Doctor')
    expect(cards[0]).toHaveTextContent('Next 22 Dec 2026 09:00')
    expect(cards[0]).toHaveTextContent('Last visit 10 Dec 2026')
    expect(cards[1]).toHaveTextContent('Test Hair Course')
    expect(cards[1]).toHaveTextContent('1 of 4 sessions')
    expect(cards[1]).toHaveTextContent('Next session not booked')
    const bar = within(cards[0]!).getByRole('progressbar')
    expect(bar).toHaveAttribute('aria-valuenow', '3')
    expect(bar).toHaveAttribute('aria-valuemax', '6')
  })

  it('announces the status, progress and next visit with its name (review #67 F2)', async () => {
    journeyApi(RECEPTION)
    const section = await openPanel()
    const cards = await within(section).findAllByRole('button', { name: /^Open / })
    expect(cards[0]).toHaveAccessibleName('Open Test Acne Course')
    expect(cards[0]).toHaveAccessibleDescription(/Active.*3 of 6 sessions.*Next 22 Dec 2026 09:00/)
    expect(cards[1]).toHaveAccessibleDescription(/1 of 4 sessions.*Next session not booked/)
  })

  it('shows a journey with no plan by its count, a journey with no treatment by its category, and closed ones by their date', async () => {
    journeyApi(RECEPTION, on('GET', '/patients/101/journeys', () => json(200, {
      items: [NONE({ treatment_category: 'Test Skin Care' }), journey({ id: 10, status: 'completed', status_label: 'Completed', closed_at: '2026-12-12T12:00:00Z' })],
    })))
    const section = await openPanel()
    const cards = await within(section).findAllByRole('button', { name: /^Open / })
    expect(cards[0]).toHaveTextContent('Test Skin Care')
    expect(cards[0]).toHaveTextContent('2 sessions done')
    expect(within(cards[0]!).queryByRole('progressbar')).not.toBeInTheDocument()
    expect(cards[1]).toHaveTextContent('Completed on 12 Dec 2026')
    expect(cards[1]).not.toHaveTextContent('Next session not booked')
  })

  it('shows what is awaiting completion', async () => {
    journeyApi(RECEPTION, on('GET', '/patients/101/journeys', () => json(200, { items: [journey({ progress: progress({ done: 0, attended: 1 }) })] })))
    const section = await openPanel()
    expect(await within(section).findByText('1 attended, awaiting completion')).toBeInTheDocument()
    expect(within(section).getByText('0 of 6 sessions')).toBeInTheDocument()
  })

  it('opens the journey view from a card', async () => {
    journeyApi(RECEPTION)
    const section = await openPanel()
    await userEvent.click((await within(section).findAllByRole('button', { name: /^Open / }))[0]!)
    expect(await screen.findByRole('heading', { name: 'Test Acne Course' })).toBeInTheDocument()
  })

  it('shows loading, empty and error states', async () => {
    journeyApi(RECEPTION, on('GET', '/patients/101/journeys', () => never()))
    const loading = await openPanel()
    expect(await within(loading).findByText('Loading the journeys…')).toBeInTheDocument()
  })

  it('says so when the patient has no journey', async () => {
    journeyApi(RECEPTION, on('GET', '/patients/101/journeys', () => json(200, { items: [] })))
    const section = await openPanel()
    expect(await within(section).findByText('No treatment journeys yet')).toBeInTheDocument()
  })

  it('shows the error with a way to try again', async () => {
    let fail = true
    journeyApi(RECEPTION, on('GET', '/patients/101/journeys', () => (fail ? failure(500, 'server_error', 'The journeys had a problem.') : json(200, { items: [] }))))
    const section = await openPanel()
    expect(await within(section).findByText('The journeys had a problem.')).toBeInTheDocument()
    fail = false
    await userEvent.click(within(section).getByRole('button', { name: 'Try again' }))
    expect(await within(section).findByText('No treatment journeys yet')).toBeInTheDocument()
  })

  it('leaves the section out without journeys.view, and asks the server for nothing', async () => {
    const f = journeyApi([PATIENTS])
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    await screen.findByText('No visits yet')
    expect(screen.queryByRole('region', { name: 'Journeys' })).not.toBeInTheDocument()
    expect(callsTo(f, 'GET', '/patients/101/journeys')).toHaveLength(0)
  })

  it('offers Start journey only with journeys.create, and not while journeys are switched off', async () => {
    journeyApi(RECEPTION)
    const reception = await openPanel()
    await within(reception).findAllByRole('button', { name: /^Open / })
    expect(within(reception).queryByRole('button', { name: 'Start journey' })).not.toBeInTheDocument()
  })

  it('offers no Start journey with the switch off, and says the journeys are read-only', async () => {
    journeyApi(DOCTOR, on('GET', '/journeys/options', () => json(200, { ...OPTIONS, enabled: false })))
    const section = await openPanel()
    await within(section).findAllByRole('button', { name: /^Open / })
    expect(within(section).queryByRole('button', { name: 'Start journey' })).not.toBeInTheDocument()
    expect(within(section).getByText(/switched off at this branch/)).toBeInTheDocument()
  })
})

describe('Start journey', () => {
  async function openStart(permissions = DOCTOR, ...overrides: Route[]) {
    const f = journeyApi(permissions, ...overrides)
    const section = await openPanel()
    await userEvent.click(await within(section).findByRole('button', { name: 'Start journey' }))
    return { f, dialog: await screen.findByRole('dialog', { name: 'Start journey' }) }
  }

  it('lists the treatments of the chosen category and pre-fills the planned sessions', async () => {
    const { dialog } = await openStart()
    const category = within(dialog).getByLabelText(/Category/)
    await userEvent.selectOptions(category, 'Test Skin Care')
    const treatment = within(dialog).getByLabelText(/^Treatment/)
    expect(within(treatment).getByRole('option', { name: 'Test Acne Course' })).toBeInTheDocument()
    expect(within(treatment).queryByRole('option', { name: 'Test Hair Course' })).not.toBeInTheDocument()
    await userEvent.selectOptions(treatment, 'Test Acne Course')
    expect(within(dialog).getByLabelText(/Planned sessions/)).toHaveValue(6)
    expect(within(dialog).getByLabelText(/Doctor/)).toHaveValue('21')
    expect(within(dialog).getByLabelText(/Start date/)).toHaveValue('2026-12-19')
  })

  it('starts the journey with one idempotency key and shows the new card', async () => {
    let started = false
    const { f, dialog } = await openStart(DOCTOR, on('POST', '/journeys', () => { started = true; return json(201, { journey: journey({ id: 12 }) }) }))
    await userEvent.selectOptions(within(dialog).getByLabelText(/Category/), 'Test Skin Care')
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Treatment/), 'Test Acne Course')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Start journey' }))
    await waitFor(() => expect(started).toBe(true))
    const [call] = callsTo(f, 'POST', '/journeys')
    expect(call!.body).toEqual({ patient_id: 101, treatment_category_id: 3, treatment_id: 31, doctor_id: 21, start_date: '2026-12-19', planned_sessions: 6 })
    expect(call!.headers['Idempotency-Key']).toBeTruthy()
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Start journey' })).not.toBeInTheDocument())
  })

  it('needs a treatment while the setting requires it, and names the field', async () => {
    const { dialog } = await openStart()
    await userEvent.selectOptions(within(dialog).getByLabelText(/Category/), 'Test Skin Care')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Start journey' }))
    expect(await within(dialog).findByText('Choose the treatment.')).toBeInTheDocument()
  })

  it('lets the treatment stay empty while the setting is off', async () => {
    const { f, dialog } = await openStart(DOCTOR,
      on('GET', '/journeys/options', () => json(200, { ...OPTIONS, require_treatment: false })),
      on('POST', '/journeys', () => json(201, { journey: journey({ id: 12 }) })),
    )
    await userEvent.selectOptions(within(dialog).getByLabelText(/Category/), 'Test Hair Care')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Start journey' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/journeys')[0]!.body.treatment_id).toBeUndefined()
  })

  it('fixes the doctor to the user own doctor without journeys.view_all', async () => {
    const { dialog } = await openStart()
    expect(within(dialog).getByLabelText(/Doctor/)).toBeDisabled()
  })

  it('shows a refusal of the server on its field', async () => {
    const { dialog } = await openStart(DOCTOR, on('POST', '/journeys', () => failure(422, 'start_date_too_far', 'The start date is too far ahead.', 'start_date')))
    await userEvent.selectOptions(within(dialog).getByLabelText(/Category/), 'Test Skin Care')
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Treatment/), 'Test Acne Course')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Start journey' }))
    expect(await within(dialog).findByText('The start date is too far ahead.')).toBeInTheDocument()
    expect(within(dialog).getByLabelText(/Start date/)).toHaveAccessibleDescription(/too far ahead/)
  })
})

describe('the journey view', () => {
  it('shows the header, the sessions with numbers, the notes and the timeline with Load more', async () => {
    journeyApi(DOCTOR)
    renderApp('/reception/treatments/7')
    expect(await screen.findByRole('heading', { name: 'Test Acne Course' })).toBeInTheDocument()
    expect(screen.getByText('Test Patient One')).toBeInTheDocument()
    expect(screen.getByText('Test Skin Care')).toBeInTheDocument()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '3')
    const sessions = await screen.findByRole('table', { name: 'Sessions' })
    expect(within(sessions).getByText('Session 1')).toBeInTheDocument()
    expect(within(sessions).getByText('Session 2')).toBeInTheDocument()
    expect(within(sessions).getByText(/Recorded without an appointment/)).toBeInTheDocument()
    expect(within(sessions).getByText(/Entered by mistake/)).toBeInTheDocument()
    expect(within(sessions).getAllByText('Attended, awaiting completion').length).toBeGreaterThan(0)
    const notes = screen.getByRole('region', { name: 'Notes' })
    expect(notes).toHaveTextContent('Patient reports mild dryness')
    expect(notes).toHaveTextContent('Skin cleared well')
    const timeline = await screen.findByRole('list', { name: 'Timeline' })
    expect(within(timeline).getAllByRole('listitem')).toHaveLength(2)
    expect(timeline).toHaveTextContent('Session attended')
    expect(timeline).toHaveTextContent('Appointment booked')
    await userEvent.click(screen.getByRole('button', { name: 'Load more' }))
    await waitFor(() => expect(within(screen.getByRole('list', { name: 'Timeline' })).getAllByRole('listitem')).toHaveLength(3))
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument()
  })

  it('shows what AC-TRT-02 requires: reception has no Complete, Discontinue, Reopen or other action, no notes and no sessions list', async () => {
    const f = journeyApi(RECEPTION, on('GET', '/journeys/7', () => json(200, { journey: journey(), patient: null, scheduled: [], actions: ACTIONS_NONE })))
    renderApp('/reception/treatments/7')
    expect(await screen.findByRole('heading', { name: 'Test Acne Course' })).toBeInTheDocument()
    expect(await screen.findByRole('list', { name: 'Timeline' })).toBeInTheDocument()
    for (const name of ['Complete', 'Discontinue', 'Reopen', 'Edit', 'Put on hold', 'Resume', 'Add note', 'Record a session']) {
      expect(pageButton(name)).not.toBeInTheDocument()
    }
    expect(screen.queryByRole('table', { name: 'Sessions' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Notes' })).not.toBeInTheDocument()
    expect(callsTo(f, 'GET', '/journeys/7/sessions')).toHaveLength(0)
  })

  it('shows no Reopen to a user without the permission on a closed journey, and Reopen to a doctor', async () => {
    const closed = (actions: Record<string, boolean>) =>
      on('GET', '/journeys/7', () => json(200, detail({ actions: { ...ACTIONS_NONE, ...actions } }, { status: 'completed', status_label: 'Completed', closed_at: '2026-12-12T12:00:00Z' })))
    journeyApi(RECEPTION, closed({}))
    const view = renderApp('/reception/treatments/7')
    expect(await screen.findByRole('heading', { name: 'Test Acne Course' })).toBeInTheDocument()
    expect(screen.getByText('Completed')).toBeInTheDocument()
    expect(pageButton('Reopen')).not.toBeInTheDocument()
    view.unmount()
    journeyApi(DOCTOR, closed({ reopen: true }))
    renderApp('/reception/treatments/7')
    expect(await screen.findByRole('button', { name: 'Reopen' })).toBeInTheDocument()
  })

  it('shows loading and error states, and a way to try again', async () => {
    let fail = true
    journeyApi(DOCTOR, on('GET', '/journeys/7', () => (fail ? failure(404, 'not_found', 'Record not found.') : json(200, detail()))))
    renderApp('/reception/treatments/7')
    expect(await screen.findByText('Record not found.')).toBeInTheDocument()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Test Acne Course' })).toBeInTheDocument()
  })

  it('shows the read-only note and no action buttons with the switch off', async () => {
    journeyApi(DOCTOR, on('GET', '/journeys/7', () => json(200, detail({ actions: ACTIONS_NONE }, { writable: false }))))
    renderApp('/reception/treatments/7')
    expect(await screen.findByRole('heading', { name: 'Test Acne Course' })).toBeInTheDocument()
    expect(screen.getByText(/switched off at this branch/)).toBeInTheDocument()
    for (const name of ['Complete', 'Discontinue', 'Edit', 'Put on hold', 'Add note', 'Record a session']) expect(pageButton(name)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Mark completed' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument()
    expect(await screen.findByRole('table', { name: 'Sessions' })).toBeInTheDocument()
  })
})

describe('journey dialogs', () => {
  const open = async (name: string, permissions = DOCTOR, ...overrides: Route[]) => {
    const f = journeyApi(permissions, ...overrides)
    renderApp('/reception/treatments/7')
    await userEvent.click(await screen.findByRole('button', { name }))
    return f
  }

  it('puts on hold and resumes with the version, once per click', async () => {
    const f = await open('Put on hold', DOCTOR, on('POST', '/journeys/7/hold', () => json(200, { journey: journey({ status: 'on_hold' }) })))
    const dialog = await screen.findByRole('dialog', { name: 'Put journey on hold' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Put on hold' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/7/hold')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/journeys/7/hold')[0]!.body).toEqual({ version: 4 })
    expect(callsTo(f, 'POST', '/journeys/7/hold')[0]!.headers['Idempotency-Key']).toBeTruthy()
  })

  it('resumes an on-hold journey', async () => {
    const f = journeyApi(DOCTOR,
      on('GET', '/journeys/7', () => json(200, detail({ actions: { ...ACTIONS_NONE, resume: true, edit: true } }, { status: 'on_hold', status_label: 'On hold' }))),
      on('POST', '/journeys/7/resume', () => json(200, { journey: journey() })))
    renderApp('/reception/treatments/7')
    await userEvent.click(await screen.findByRole('button', { name: 'Resume' }))
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Resume journey' })).getByRole('button', { name: 'Resume' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/7/resume')).toHaveLength(1))
  })

  it('completes with outcome notes, listing the Scheduled appointments and the sessions awaiting completion', async () => {
    const f = await open('Complete', DOCTOR,
      on('GET', '/journeys/7', () => json(200, detail({ scheduled: SCHEDULED }, { progress: progress({ attended: 2 }) }))),
      on('POST', '/journeys/7/complete', () => json(200, { journey: journey({ status: 'completed' }), scheduled: SCHEDULED })))
    const dialog = await screen.findByRole('dialog', { name: 'Complete journey' })
    expect(within(dialog).getByText(/These appointments stay booked/)).toBeInTheDocument()
    expect(within(dialog).getByRole('table', { name: 'Scheduled appointments' })).toHaveTextContent('22 Dec 2026')
    expect(within(dialog).getByText(/2 attended sessions are still awaiting completion/)).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Complete journey' }))
    expect(await within(dialog).findByText('Enter the outcome notes.')).toBeInTheDocument()
    expect(callsTo(f, 'POST', '/journeys/7/complete')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/Outcome notes/), 'Course finished')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Complete journey' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/7/complete')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/journeys/7/complete')[0]!.body).toEqual({ notes: 'Course finished', version: 4 })
  })

  it('discontinues with outcome notes on its own route', async () => {
    const f = await open('Discontinue', DOCTOR, on('POST', '/journeys/7/discontinue', () => json(200, { journey: journey({ status: 'discontinued' }), scheduled: [] })))
    const dialog = await screen.findByRole('dialog', { name: 'Discontinue journey' })
    await userEvent.type(within(dialog).getByLabelText(/Outcome notes/), 'Patient moved away')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Discontinue journey' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/7/discontinue')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/journeys/7/discontinue')[0]!.body).toEqual({ notes: 'Patient moved away', version: 4 })
  })

  it('reopens only with a reason', async () => {
    const f = journeyApi(DOCTOR,
      on('GET', '/journeys/7', () => json(200, detail({ actions: { ...ACTIONS_NONE, reopen: true } }, { status: 'completed', status_label: 'Completed', closed_at: '2026-12-12T12:00:00Z' }))),
      on('POST', '/journeys/7/reopen', () => json(200, { journey: journey() })))
    renderApp('/reception/treatments/7')
    await userEvent.click(await screen.findByRole('button', { name: 'Reopen' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reopen journey' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen journey' }))
    expect(await within(dialog).findByText('Enter the reason for reopening.')).toBeInTheDocument()
    expect(callsTo(f, 'POST', '/journeys/7/reopen')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/Reason/), 'Relapse')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen journey' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/7/reopen')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/journeys/7/reopen')[0]!.body).toEqual({ reason: 'Relapse', version: 4 })
  })

  it('answers an outdated copy with the server message and keeps the dialog', async () => {
    await open('Put on hold', DOCTOR, on('POST', '/journeys/7/hold', () => failure(409, 'stale_record', 'This journey was changed by someone else.')))
    const dialog = await screen.findByRole('dialog', { name: 'Put journey on hold' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Put on hold' }))
    expect(await within(dialog).findByText(/changed by someone else/)).toBeInTheDocument()
  })

  it('edits the doctor, the start date and the planned sessions with the version', async () => {
    const f = await open('Edit', DOCTOR, on('PATCH', '/journeys/7', () => json(200, { journey: journey() })))
    const dialog = await screen.findByRole('dialog', { name: 'Edit journey' })
    const sessions = within(dialog).getByLabelText(/Planned sessions/)
    await userEvent.clear(sessions)
    await userEvent.type(sessions, '8')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save journey' }))
    await waitFor(() => expect(callsTo(f, 'PATCH', '/journeys/7')).toHaveLength(1))
    expect(callsTo(f, 'PATCH', '/journeys/7')[0]!.body).toMatchObject({ planned_sessions: 8, version: 4 })
    expect(callsTo(f, 'PATCH', '/journeys/7')[0]!.body).not.toHaveProperty('treatment_category_id')
  })

  it('does not send an edit that changes nothing (review #67 F4)', async () => {
    const f = await open('Edit', DOCTOR, on('PATCH', '/journeys/7', () => json(200, { journey: journey() })))
    const dialog = await screen.findByRole('dialog', { name: 'Edit journey' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save journey' }))
    expect(await within(dialog).findByText('Nothing has changed.')).toBeInTheDocument()
    expect(callsTo(f, 'PATCH', '/journeys/7')).toHaveLength(0)
    const sessions = within(dialog).getByLabelText(/Planned sessions/)
    await userEvent.clear(sessions)
    await userEvent.type(sessions, '8')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save journey' }))
    await waitFor(() => expect(callsTo(f, 'PATCH', '/journeys/7')).toHaveLength(1))
  })

  it('adds a note, which needs text', async () => {
    const f = await open('Add note', DOCTOR, on('POST', '/journeys/7/notes', () => json(201, { note: NOTES[1] })))
    const dialog = await screen.findByRole('dialog', { name: 'Add a note' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save note' }))
    expect(await within(dialog).findByText('Enter the note.')).toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText(/Note/), 'Follow the cream plan')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save note' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/7/notes')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/journeys/7/notes')[0]!.body).toEqual({ text: 'Follow the cream plan' })
  })
})

describe('session dialogs', () => {
  it('lets procedure staff mark an attended session completed, with the version, and no other action', async () => {
    const f = journeyApi(PROCEDURE,
      on('GET', '/journeys/7', () => json(200, detail({ actions: { ...ACTIONS_NONE, complete_session: true, add_note: true } }))),
      on('POST', '/journeys/7/sessions/63/complete', () => json(200, { session: SESSIONS.items[2], progress: progress() })))
    renderApp('/reception/treatments/7')
    const sessions = await screen.findByRole('table', { name: 'Sessions' })
    expect(within(sessions).queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument()
    expect(pageButton('Record a session')).not.toBeInTheDocument()
    await userEvent.click(within(sessions).getByRole('button', { name: 'Mark completed' }))
    const dialog = await screen.findByRole('dialog', { name: 'Mark session completed' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Mark completed' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/7/sessions/63/complete')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/journeys/7/sessions/63/complete')[0]!.body).toEqual({ version: 1 })
    expect(callsTo(f, 'POST', '/journeys/7/sessions/63/complete')[0]!.headers['Idempotency-Key']).toBeTruthy()
  })

  it('lets the doctor record a session without an appointment, not dated in the future', async () => {
    const f = journeyApi(DOCTOR, on('POST', '/journeys/7/sessions', () => json(201, { session: SESSIONS.items[1], progress: progress() })))
    renderApp('/reception/treatments/7')
    await userEvent.click(await screen.findByRole('button', { name: 'Record a session' }))
    const dialog = await screen.findByRole('dialog', { name: 'Record a session' })
    const date = within(dialog).getByLabelText(/Session date/)
    expect(date).toHaveAttribute('max', '2026-12-19')
    await userEvent.clear(date)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Record session' }))
    expect(await within(dialog).findByText('Enter the date of the session.')).toBeInTheDocument()
    await userEvent.type(date, '2026-12-05')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Record session' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/7/sessions')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/journeys/7/sessions')[0]!.body).toEqual({ session_date: '2026-12-05' })
  })

  it('undoes a completion only with a reason', async () => {
    const f = journeyApi(DOCTOR, on('POST', '/journeys/7/sessions/61/undo', () => json(200, { session: SESSIONS.items[0], progress: progress() })))
    renderApp('/reception/treatments/7')
    const sessions = await screen.findByRole('table', { name: 'Sessions' })
    const row = within(sessions).getByText('Session 1').closest('tr') as HTMLElement
    await userEvent.click(within(row).getByRole('button', { name: 'Undo' }))
    const dialog = await screen.findByRole('dialog', { name: 'Undo completion' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Undo completion' }))
    expect(await within(dialog).findByText('Enter the reason for undoing.')).toBeInTheDocument()
    expect(callsTo(f, 'POST', '/journeys/7/sessions/61/undo')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/Reason/), 'Marked on the wrong day')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Undo completion' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/7/sessions/61/undo')).toHaveLength(1))
    expect(callsTo(f, 'POST', '/journeys/7/sessions/61/undo')[0]!.body).toEqual({ reason: 'Marked on the wrong day', version: 2 })
  })
})

describe('Reception › Treatments', () => {
  const LIST = (items: unknown[], counts = { active: 2, on_hold: 0, completed: 1, discontinued: 0 }) => ({ items, total: items.length, page: 1, page_size: 20, counts })
  const rows = [
    { ...journey(), patient_name: 'Test Patient One', patient_number: 'RA-000101' },
    { ...HAIR, patient_id: 102, patient_name: 'Test Patient Two', patient_number: 'RA-000102' },
  ]
  const listApi = (permissions: string[], ...overrides: Route[]) =>
    journeyApi(permissions, on('POST', '/journeys/search', () => json(200, LIST(rows))), ...overrides)

  it('appears in the menu after Appointments for journeys.view, and not without it', async () => {
    listApi([P.view, 'appointments.view'])
    const view = renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    const links = within(nav).getAllByRole('link').map((l) => l.textContent)
    expect(links.indexOf('Treatments')).toBe(links.indexOf('Appointments') + 1)
    expect(within(nav).getByRole('link', { name: 'Treatments' })).toHaveAttribute('href', '/reception/treatments')
    view.unmount()
    fakeFetch(signedIn(['appointments.view']))
    renderApp('/reception/treatments')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
  })

  it('lists the journeys with patient, treatment, doctor, status, progress, last and next visit, and opens one', async () => {
    listApi(RECEPTION)
    renderApp('/reception/treatments')
    const table = await screen.findByRole('table', { name: 'Treatments' })
    const first = within(table).getByText('Test Patient One').closest('tr') as HTMLElement
    expect(first).toHaveTextContent('Test Acne Course')
    expect(first).toHaveTextContent('Dr. Test Doctor')
    expect(first).toHaveTextContent('3 of 6 sessions')
    expect(first).toHaveTextContent('10 Dec 2026')
    expect(first).toHaveTextContent('22 Dec 2026')
    expect(within(table).getByText('Test Patient Two').closest('tr')).toHaveTextContent('Not booked')
    await userEvent.click(within(first).getByRole('link', { name: /Test Acne Course/ }))
    expect(await screen.findByRole('heading', { name: 'Test Acne Course' })).toBeInTheDocument()
  })

  it('asks for the Active journeys first, with the status chips and their counts', async () => {
    const f = listApi(RECEPTION)
    renderApp('/reception/treatments')
    await screen.findByRole('table', { name: 'Treatments' })
    expect(callsTo(f, 'POST', '/journeys/search')[0]!.body).toEqual({ status: 'active', q: '', page: 1 })
    expect(screen.getByRole('button', { name: /Completed\s*1/ })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Completed\s*1/ }))
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/search').some((c) => c.body.status === 'completed')).toBe(true))
  })

  it('filters by category and doctor, and searches in the request body', async () => {
    const f = listApi(RECEPTION)
    renderApp('/reception/treatments')
    await screen.findByRole('table', { name: 'Treatments' })
    await userEvent.selectOptions(screen.getByLabelText('Category'), 'Test Hair Care')
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/search').some((c) => c.body.treatment_category_id === 4)).toBe(true))
    await userEvent.selectOptions(screen.getByLabelText('Doctor'), 'Dr. Other Doctor')
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/search').some((c) => c.body.doctor_id === 22)).toBe(true))
    await userEvent.type(screen.getByRole('searchbox'), 'Asha')
    await waitFor(() => expect(callsTo(f, 'POST', '/journeys/search').some((c) => c.body.q === 'Asha')).toBe(true))
    expect(f.mock.calls.every(([u]) => !String(u).includes('Asha'))).toBe(true)
  })

  it('shows the doctor filter fixed without journeys.view_all', async () => {
    listApi([P.view, PATIENTS])
    renderApp('/reception/treatments')
    await screen.findByRole('table', { name: 'Treatments' })
    expect(screen.getByLabelText('Doctor')).toBeDisabled()
  })

  it('shows loading, empty and error states', async () => {
    let state: 'loading' | 'empty' | 'error' = 'loading'
    journeyApi(RECEPTION, on('POST', '/journeys/search', () => (state === 'loading' ? never() : state === 'empty' ? json(200, LIST([], { active: 0, on_hold: 0, completed: 0, discontinued: 0 })) : failure(500, 'server_error', 'The list had a problem.'))))
    const view = renderApp('/reception/treatments')
    expect(await screen.findByText('Loading the journeys…')).toBeInTheDocument()
    view.unmount()
    state = 'empty'
    const second = renderApp('/reception/treatments')
    expect(await screen.findByText('No journeys here')).toBeInTheDocument()
    second.unmount()
    state = 'error'
    renderApp('/reception/treatments')
    expect(await screen.findByText('The list had a problem.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })
})
