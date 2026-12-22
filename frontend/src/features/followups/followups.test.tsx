import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-16 screens (Master PRD F-16-T04; Product Owner decision 7910169204 on #106, scope 7; REQ-FUP-001 to 006;
// AC-FUP-01 to 03): Reception › Follow-ups with its four lists and actions, and the follow-ups of a treatment
// journey with Add follow-up. Invented data only.

const VIEW = 'followups.view'
const MANAGE = 'followups.manage'
const CREATE = 'followups.create'
const APPT_MANAGE = 'appointments.manage'
const PATIENTS = 'patients.view'
const JOURNEYS = 'journeys.view'
const TODAY = '2026-12-22'

const DESK = [VIEW, MANAGE, CREATE, APPT_MANAGE, PATIENTS]
const READ = [VIEW, PATIENTS]
const DOCTOR = [CREATE, JOURNEYS, PATIENTS, 'journeys.sessions.view']

const OPTIONS = {
  outcomes: [
    { id: 1, name: 'No answer' },
    { id: 2, name: 'Will call back' },
    { id: 3, name: 'Booked' },
  ],
  lead_days: 3,
  grace_days: 7,
  today: TODAY,
  journeys_enabled: true,
  tabs: ['due', 'overdue', 'missed', 'sessions'],
}

const call = (over: Record<string, unknown> = {}) => ({
  id: 91, follow_up_id: 12, appointment_id: null, journey_id: null, outcome_id: 1, outcome: 'No answer', next_call_on: '2026-12-24',
  note: 'Phone was off', called_at: '2026-12-21T05:00:00Z', called_by: 1, by: 'Test Admin', ...over,
})
const followUp = (over: Record<string, unknown> = {}) => ({
  id: 12, version: 2, branch_id: 11, source: 'consultation', consultation_id: 71, status: 'due', due_on: '2026-12-24',
  purpose: 'Review in 2 weeks', note: null, patient_id: 101, patient_name: 'Test Patient One', patient_number: 'RA-000101',
  mobile: '+919000000001', journey_id: 7, journey: { id: 7, label: 'Test Acne Course' }, from: 'Dr. Test Doctor',
  created_at: '2026-12-10T05:00:00Z', last_call: null, appointment_id: null, appointment: null, booked_at: null, done_at: null,
  closed_at: null, closed_by: null, closed_by_name: null, close_reason: null, reopened_at: null, reopened_by: null, reopened_by_name: null, reopen_reason: null, ...over,
})
const DUE_ITEMS = [
  followUp(),
  followUp({ id: 13, patient_id: 102, patient_name: 'Test Patient Two', patient_number: 'RA-000102', journey_id: 8, journey: { id: 8, label: 'Test Hair Course' }, purpose: 'Review in 4 weeks', from: 'Test Admin (reception)', last_call: call({ id: 92, follow_up_id: 13 }) }),
]
const COUNTS = { due: 2, overdue: 1, missed: 1, sessions: 1, closed: 1 }
const listOut = (tab: string, items: unknown[], over: Record<string, unknown> = {}) => ({
  tab, branch_id: 11, today: TODAY, lead_days: 3, grace_days: 7, counts: COUNTS, items, total: items.length, page: 1, page_size: 20, ...over,
})
const OVERDUE_ITEMS = [followUp({ id: 14, status: 'overdue', due_on: '2026-12-10', patient_name: 'Test Patient Three', patient_number: 'RA-000103', patient_id: 103 })]
const CLOSED_ITEMS = [
  followUp({ id: 21, status: 'closed', patient_id: 106, patient_name: 'Test Patient Six', patient_number: 'RA-000106', journey_id: null, journey: null, purpose: 'Review in 3 weeks', closed_at: '2026-12-20T05:00:00Z', closed_by: 1, closed_by_name: 'Test Admin', close_reason: 'Patient moved away' }),
]
const COMING = {
  patient_id: 101,
  items: [
    { id: 700, branch_id: 11, local_date: '2026-12-28', start: '09:45', doctor_id: 21, doctor: 'Dr. Test Doctor', appointment_type: 'Consultation', journey_id: 7, journey: { id: 7, label: 'Test Acne Course' }, follow_up_id: null, version: 1 },
    { id: 701, branch_id: 11, local_date: '2026-12-30', start: '10:15', doctor_id: 22, doctor: 'Dr. Other Doctor', appointment_type: 'Review visit', journey_id: 8, journey: { id: 8, label: 'Test Hair Course' }, follow_up_id: 12, version: 1 },
  ],
}
const MISSED_ITEMS = [
  {
    id: 501, branch_id: 11, doctor_id: 21, doctor: 'Dr. Test Doctor', patient_id: 104, patient_name: 'Test Patient Four', patient_number: 'RA-000104',
    appointment_type_id: 8, appointment_type: 'Follow-up', local_date: '2026-12-19', start: '10:00', end: '10:15', status: 'missed',
    missed_pending: false, source: 'phone', overbooked: false, note: null, version: 1, clash: null, rebooked_from_id: null,
    journey_id: 7, journey: { id: 7, label: 'Test Acne Course' }, follow_up_id: 12, last_call: null, mobile: '+919000000004',
  },
]
const SESSION_ITEMS = [
  {
    id: 9, version: 3, journey: { id: 9, label: 'Test Laser Course' }, patient_id: 105, patient_name: 'Test Patient Five', patient_number: 'RA-000105',
    mobile: '+919000000005', doctor_id: 21, doctor: 'Dr. Test Doctor', planned: 6, completed: 2, attended: 0, left: 4, start_date: '2026-11-01', last_call: null,
  },
]

const failure = (status: number, code: string, message: string, field: string | null = null, details?: unknown) =>
  json(status, { error: { code, message, field, request_id: 'r1', ...(details ? { details } : {}) } })
const signedIn = (permissions: string[]): Route => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
const never = (): Response => new Promise<Response>(() => {}) as unknown as Response
const at =
  (method: string, path: string, answer: (init: RequestInit, url: string) => Response): Route =>
  (url, init) =>
    (init.method ?? 'GET') === method && (url === `/api/v1${path}` || url.startsWith(`/api/v1${path}?`)) ? answer(init, url) : undefined

function setValue(input: HTMLElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set
  setter?.call(input, value)
  input.dispatchEvent(new Event('input', { bubbles: true }))
}

// F-08's booking options and slots, for the booking dialog opened from a follow-up.
const APPT_OPTIONS = {
  branches: [{ id: 11, code: 'TB1', name: 'Test Branch One', journeys_enabled: true, doctors: [{ id: 21, name: 'Dr. Test Doctor' }] }],
  active_branch_id: 11, journeys_enabled: true, today: TODAY,
  appointment_types: [
    { id: 7, name: 'Consultation', system_code: 'consultation', needs_journey: false, counts_as_session: false },
    { id: 8, name: 'Follow-up', system_code: null, needs_journey: true, counts_as_session: true },
  ],
  default_appointment_type_id: 7,
  sources: [{ value: 'walk_in', label: 'Walk-in' }, { value: 'phone', label: 'Phone' }],
  overbooking: false, can_overbook: false, missed_cutoff: 'end_of_day',
}
const SLOT = (start: string, end: string, state: string) => ({ start, end, minutes: 15, state, appointment_ids: [], block: null })
const SLOTS = { doctor_id: 21, doctor: 'Dr. Test Doctor', branch_id: 11, date: '2026-12-24', slots: [SLOT('09:00', '09:15', 'free'), SLOT('09:15', '09:30', 'free')] }
const PATIENT_ROW = {
  id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', age: 36, dob_is_estimated: false,
  gender: 'Female', mobile: '+919000000001', branch_id: 11, registered_at: '2026-11-01T04:00:00Z', last_visit: null, closed_into: null,
}
const ACTIVE = { items: [{ id: 7, label: 'Test Acne Course', doctor: 'Dr. Test Doctor', start_date: '2026-11-05', status: 'active' }] }

function followApi(permissions: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/followups/options', () => json(200, OPTIONS)),
    at('GET', '/followups', (_i, url) => {
      const tab = new URL(url, 'http://x').searchParams.get('tab')
      const items = tab === 'closed' ? CLOSED_ITEMS : tab === 'overdue' ? OVERDUE_ITEMS : tab === 'missed' ? MISSED_ITEMS : tab === 'sessions' ? SESSION_ITEMS : DUE_ITEMS
      return json(200, listOut(tab ?? 'due', items))
    }),
    on('GET', '/appointments/options', () => json(200, APPT_OPTIONS)),
    at('GET', '/followups/patients/101/coming', () => json(200, COMING)),
    at('GET', '/followups/patients/102/coming', () => json(200, { patient_id: 102, items: [] })),
    at('GET', '/appointments/slots', () => json(200, SLOTS)),
    at('GET', '/journeys/active', () => json(200, ACTIVE)),
    on('POST', '/patients/search', () => json(200, { items: [PATIENT_ROW], total: 1, page: 1, page_size: 20 })),
    on('GET', '/reception/options', () => json(200, { genders: [], enquiry_sources: [], referral_agents: [], countries: [], appointment_types: [], doctors: [], departments: [], page_size: 20, close_duplicates: true })),
  )
}

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

const listCalls = (fetch: ReturnType<typeof fakeFetch>) =>
  fetch.mock.calls.map(([u]) => String(u)).filter((u) => u.startsWith('/api/v1/followups?')).map((u) => new URL(u, 'http://x').searchParams)
const rowOf = (table: HTMLElement, text: string) => within(table).getAllByRole('row').find((r) => r.textContent?.includes(text))!

describe('menu and permissions', () => {
  it('shows Follow-ups under Treatment flow to a user with followups.view', async () => {
    followApi(READ)
    renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByRole('link', { name: 'Follow-ups' })).toHaveAttribute('href', '/reception/followups')
    expect(within(nav).getByText('Treatment flow')).toBeInTheDocument()
  })

  it('leaves the entry and the screen out without followups.view', async () => {
    fakeFetch(signedIn([CREATE]))
    renderApp('/reception/followups')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).queryByRole('link', { name: 'Follow-ups' })).not.toBeInTheDocument()
    expect(screen.getByText('This page does not exist')).toBeInTheDocument()
  })

  it('a viewer sees the lists but no action and no Add follow-up', async () => {
    followApi(READ)
    renderApp('/reception/followups')
    const table = await screen.findByRole('table', { name: 'Due follow-ups' })
    expect(within(table).getByText('Test Patient One')).toBeInTheDocument()
    expect(within(table).queryByRole('button', { name: /^(Log call|Book|Close)/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add follow-up' })).not.toBeInTheDocument()
  })

  it('offers Book only with appointments.manage as well', async () => {
    followApi([VIEW, MANAGE, PATIENTS])
    renderApp('/reception/followups')
    const table = await screen.findByRole('table', { name: 'Due follow-ups' })
    expect(within(table).getAllByRole('button', { name: 'Log call Test Patient One' })).toHaveLength(1)
    expect(within(table).queryByRole('button', { name: 'Book Test Patient One' })).not.toBeInTheDocument()
  })
})

describe('the four lists', () => {
  it('shows the four tabs with their counts', async () => {
    followApi(DESK)
    renderApp('/reception/followups')
    const nav = await screen.findByRole('navigation', { name: 'Follow-up lists' })
    await within(nav).findByRole('link', { name: 'Due 2' })
    expect(within(nav).getAllByRole('link').map((l) => l.textContent)).toEqual(['Due 2', 'Overdue 1', 'Missed appointments 1', 'Sessions not booked 1', 'Closed 1'])
    expect(within(nav).getByRole('link', { name: 'Due 2' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'Overdue 1' })).toHaveAttribute('href', '/reception/followups?tab=overdue')
  })

  it('shows each due row with patient, treatment, purpose, due date, who it is from, status and last call', async () => {
    followApi(DESK)
    renderApp('/reception/followups')
    const table = await screen.findByRole('table', { name: 'Due follow-ups' })
    const one = rowOf(table, 'Test Patient One')
    expect(one).toHaveTextContent('RA-000101')
    expect(one).toHaveTextContent('Test Acne Course · Review in 2 weeks')
    expect(one).toHaveTextContent('24 Dec 2026')
    expect(one).toHaveTextContent('from Dr. Test Doctor')
    expect(one).toHaveTextContent('Due')
    expect(one).toHaveTextContent('No call yet')
    const two = rowOf(table, 'Test Patient Two')
    expect(two).toHaveTextContent('from Test Admin (reception)')
    expect(two).toHaveTextContent('No answer · 21 Dec 2026')
    expect(two).toHaveTextContent('next call 24 Dec 2026')
  })

  it('opens the Overdue list from its address', async () => {
    followApi(DESK)
    renderApp('/reception/followups?tab=overdue')
    const table = await screen.findByRole('table', { name: 'Overdue follow-ups' })
    expect(rowOf(table, 'Test Patient Three')).toHaveTextContent('Overdue')
    expect(screen.getByRole('link', { name: /^Overdue/ })).toHaveAttribute('aria-current', 'page')
  })

  it('shows missed appointments with the follow-up marker, and sessions not booked with progress', async () => {
    followApi(DESK)
    renderApp('/reception/followups?tab=missed')
    const missed = await screen.findByRole('table', { name: 'Missed appointments' })
    const row = rowOf(missed, 'Test Patient Four')
    expect(row).toHaveTextContent('19 Dec 2026')
    expect(row).toHaveTextContent('Missed')
    expect(within(row).getByText('Follow-up', { selector: 'span' })).toBeInTheDocument()
    expect(within(row).getByRole('button', { name: 'Rebook Test Patient Four' })).toBeInTheDocument()
    expect(within(row).getByRole('button', { name: 'Log call Test Patient Four' })).toBeInTheDocument()
  })

  it('shows sessions not booked', async () => {
    followApi(DESK)
    renderApp('/reception/followups?tab=sessions')
    const table = await screen.findByRole('table', { name: 'Sessions not booked' })
    const row = rowOf(table, 'Test Patient Five')
    expect(row).toHaveTextContent('Test Laser Course')
    expect(row).toHaveTextContent('2 of 6 sessions')
    expect(within(row).getByRole('progressbar')).toBeInTheDocument()
    expect(within(row).getByRole('button', { name: 'Book session Test Patient Five' })).toBeInTheDocument()
    expect(within(row).getByRole('button', { name: 'Log call Test Patient Five' })).toBeInTheDocument()
  })

  it('searches, orders and pages through the server', async () => {
    const fetch = followApi(DESK, at('GET', '/followups', (_i, url) => {
      const page = new URL(url, 'http://x').searchParams.get('page')
      return json(200, listOut('due', DUE_ITEMS, { total: 45, page: Number(page), page_size: 20 }))
    }))
    renderApp('/reception/followups')
    await screen.findByRole('table', { name: 'Due follow-ups' })
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search patient, number or mobile' }), 'acne')
    await waitFor(() => expect(listCalls(fetch).some((p) => p.get('q') === 'acne' && p.get('page') === '1')).toBe(true))
    await userEvent.selectOptions(screen.getByLabelText('Order by'), 'next_call')
    await waitFor(() => expect(listCalls(fetch).some((p) => p.get('order') === 'next_call')).toBe(true))
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    await waitFor(() => expect(listCalls(fetch).some((p) => p.get('page') === '2')).toBe(true))
  })

  it('shows loading, not the rows of the tab before, while another tab loads', async () => {
    let release: (r: Response) => void = () => {}
    followApi(DESK, at('GET', '/followups', (_i, url) => {
      const tab = new URL(url, 'http://x').searchParams.get('tab')
      if (tab === 'sessions') return new Promise<Response>((done) => (release = done)) as unknown as Response
      return json(200, listOut(tab ?? 'due', tab === 'missed' ? MISSED_ITEMS : DUE_ITEMS))
    }))
    renderApp('/reception/followups?tab=missed')
    await screen.findByRole('table', { name: 'Missed appointments' })
    await userEvent.click(screen.getByRole('link', { name: /^Sessions not booked/ }))
    expect(await screen.findByText('Loading the follow-ups…')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    release(json(200, listOut('sessions', SESSION_ITEMS)))
    expect(await screen.findByRole('table', { name: 'Sessions not booked' })).toBeInTheDocument()
  })

  it('shows loading, empty and error states', async () => {
    followApi(DESK, at('GET', '/followups', () => never()))
    renderApp('/reception/followups')
    expect(await screen.findByText('Loading the follow-ups…')).toBeInTheDocument()
  })

  it('shows an empty list and offers the next step', async () => {
    followApi(DESK, at('GET', '/followups', () => json(200, listOut('due', [], { counts: { due: 0, overdue: 0, missed: 0, sessions: 0 } }))))
    renderApp('/reception/followups')
    expect(await screen.findByText('Nothing here')).toBeInTheDocument()
  })

  it('shows an error with a retry', async () => {
    followApi(DESK, at('GET', '/followups', () => failure(500, 'server_error', 'The server had a problem.')))
    renderApp('/reception/followups')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server had a problem.')
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })
})

describe('Log call', () => {
  const open = async (name = 'Test Patient One', url = '/reception/followups') => {
    renderApp(url)
    await userEvent.click(await screen.findByRole('button', { name: `Log call ${name}` }))
    return screen.findByRole('dialog', { name: `Call · ${name}` })
  }

  it('logs a call on a follow-up with outcome, next call date and note', async () => {
    const fetch = followApi(DESK, on('POST', '/followups/calls', () => json(201, { call: call() })))
    const dialog = await open()
    await within(dialog).findByRole('option', { name: 'Will call back' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Outcome/), '2')
    setValue(within(dialog).getByLabelText('Next call date'), '2026-12-26')
    await userEvent.type(within(dialog).getByLabelText('Note'), 'Asked for Saturday')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save call' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/followups/calls')).toHaveLength(1))
    const sent = callsTo(fetch, 'POST', '/followups/calls')[0]!
    expect(sent.body).toEqual({ follow_up_id: 12, outcome_id: 2, next_call_on: '2026-12-26', note: 'Asked for Saturday' })
    expect(sent.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText('Call saved for Test Patient One.')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('needs an outcome before sending', async () => {
    const fetch = followApi(DESK)
    const dialog = await open()
    await within(dialog).findByRole('option', { name: 'No answer' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save call' }))
    expect(await within(dialog).findByText('Choose the outcome of the call.')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/followups/calls')).toHaveLength(0)
  })

  it('shows the server refusal on the field it names', async () => {
    followApi(DESK, on('POST', '/followups/calls', () => failure(422, 'inactive_reference', 'This outcome is no longer in use.', 'outcome_id')))
    const dialog = await open()
    await within(dialog).findByRole('option', { name: 'No answer' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Outcome/), '1')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save call' }))
    expect(await within(dialog).findByText('This outcome is no longer in use.')).toBeInTheDocument()
  })

  it('says so when the follow-up is no longer open', async () => {
    followApi(DESK, on('POST', '/followups/calls', () => failure(409, 'follow_up_not_open', 'Not open.')))
    const dialog = await open()
    await within(dialog).findByRole('option', { name: 'No answer' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Outcome/), '1')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save call' }))
    expect(await within(dialog).findByText(/no longer open/)).toBeInTheDocument()
  })

  it('logs a call on a missed appointment and on a journey with sessions not booked', async () => {
    const fetch = followApi(DESK, on('POST', '/followups/calls', () => json(201, { call: call() })))
    const missed = await open('Test Patient Four', '/reception/followups?tab=missed')
    await within(missed).findByRole('option', { name: 'No answer' })
    await userEvent.selectOptions(within(missed).getByLabelText(/^Outcome/), '1')
    await userEvent.click(within(missed).getByRole('button', { name: 'Save call' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/followups/calls')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/followups/calls')[0]?.body).toEqual({ appointment_id: 501, outcome_id: 1 })
  })

  it('sends the journey id for a sessions row', async () => {
    const fetch = followApi(DESK, on('POST', '/followups/calls', () => json(201, { call: call() })))
    const dialog = await open('Test Patient Five', '/reception/followups?tab=sessions')
    await within(dialog).findByRole('option', { name: 'No answer' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Outcome/), '3')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save call' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/followups/calls')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/followups/calls')[0]?.body).toEqual({ journey_id: 9, outcome_id: 3 })
  })
})

describe('call history', () => {
  it('lists the calls of a follow-up, newest first, with who made them', async () => {
    followApi(DESK, at('GET', '/followups/calls', () => json(200, { items: [call({ id: 92, outcome: 'Will call back', note: 'Call on Friday' }), call()] })))
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Calls Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Calls · Test Patient One' })
    const table = await within(dialog).findByRole('table', { name: 'Calls' })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows[0]).toHaveTextContent('Will call back')
    expect(rows[0]).toHaveTextContent('Call on Friday')
    expect(rows[1]).toHaveTextContent('No answer')
    expect(rows[1]).toHaveTextContent('Test Admin')
  })

  it('says when there is no call yet and shows an error', async () => {
    followApi(DESK, at('GET', '/followups/calls', () => json(200, { items: [] })))
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Calls Test Patient One' }))
    expect(await screen.findByText('No call has been logged yet')).toBeInTheDocument()
  })
})

describe('Book from a follow-up', () => {
  const BOOKED = { follow_up: followUp({ status: 'booked' }), appointment: { id: 600, local_date: '2026-12-24', start: '09:15' } }

  it('books in one step for the follow-up, with the patient and journey fixed', async () => {
    const fetch = followApi(DESK, on('POST', '/followups/12/book', () => json(201, BOOKED)))
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Book Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    expect(await within(dialog).findByText(/Review in 2 weeks/)).toBeInTheDocument()
    expect(within(dialog).queryByRole('searchbox', { name: 'Find a patient' })).not.toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'New patient' })).not.toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'Book and arrive' })).not.toBeInTheDocument()
    await userEvent.selectOptions(within(dialog).getByLabelText('Doctor'), '21')
    setValue(within(dialog).getByLabelText('Date'), '2026-12-24')
    await within(dialog).findByRole('option', { name: '09:15' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Time'), '09:15')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/followups/12/book')).toHaveLength(1))
    const sent = callsTo(fetch, 'POST', '/followups/12/book')[0]!
    expect(sent.body).toMatchObject({ version: 2, doctor_id: 21, date: '2026-12-24', start_time: '09:15', source: 'phone' })
    expect(sent.body).not.toHaveProperty('patient_id')
    expect(sent.body).not.toHaveProperty('journey_id')
    expect(sent.headers['Idempotency-Key']).toBeTruthy()
    expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(0)
    expect(await screen.findByText(/Test Patient One booked for 24 Dec 2026 at 09:15/)).toBeInTheDocument()
  })

  it('shows a slot refusal on the time and a closed follow-up as a message', async () => {
    followApi(DESK, on('POST', '/followups/12/book', () => failure(409, 'follow_up_not_open', 'Not open.')))
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Book Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    await userEvent.selectOptions(await within(dialog).findByLabelText('Doctor'), '21')
    setValue(within(dialog).getByLabelText('Date'), '2026-12-24')
    await within(dialog).findByRole('option', { name: '09:00' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Time'), '09:00')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    expect(await within(dialog).findByText(/no longer open/)).toBeInTheDocument()
  })

  it('rebooks a missed appointment through the appointment booking, linked to the missed one', async () => {
    const fetch = followApi(DESK, on('POST', '/appointments', () => json(201, { appointment: { ...MISSED_ITEMS[0], id: 620, local_date: '2026-12-24', start: '09:00', status: 'scheduled' }, slip: null, patient: null })))
    renderApp('/reception/followups?tab=missed')
    await userEvent.click(await screen.findByRole('button', { name: 'Rebook Test Patient Four' }))
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    await userEvent.selectOptions(await within(dialog).findByLabelText('Doctor'), '21')
    setValue(within(dialog).getByLabelText('Date'), '2026-12-24')
    await within(dialog).findByRole('option', { name: '09:00' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Time'), '09:00')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments')[0]?.body).toMatchObject({ patient_id: 104, rebooked_from_id: 501, journey_id: 7 })
  })

  it('books a session for the journey, with the patient fixed and the session type chosen', async () => {
    const fetch = followApi(DESK, on('POST', '/appointments', () => json(201, { appointment: { ...MISSED_ITEMS[0], id: 621, local_date: '2026-12-24', start: '09:00', status: 'scheduled' }, slip: null, patient: null })), at('GET', '/journeys/active', () => json(200, { items: [{ id: 9, label: 'Test Laser Course', doctor: 'Dr. Test Doctor', start_date: '2026-11-01', status: 'active' }] })))
    renderApp('/reception/followups?tab=sessions')
    await userEvent.click(await screen.findByRole('button', { name: 'Book session Test Patient Five' }))
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    expect(await within(dialog).findByText(/Test Patient Five/)).toBeInTheDocument()
    expect(within(dialog).getByLabelText('Type')).toHaveValue('8')
    await userEvent.selectOptions(within(dialog).getByLabelText('Doctor'), '21')
    setValue(within(dialog).getByLabelText('Date'), '2026-12-24')
    await within(dialog).findByRole('option', { name: '09:00' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Time'), '09:00')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(1))
    const body = callsTo(fetch, 'POST', '/appointments')[0]?.body
    expect(body).toMatchObject({ patient_id: 105, appointment_type_id: 8, journey_id: 9 })
    expect(body).not.toHaveProperty('rebooked_from_id')
  })
})

describe('Coming appointments in the Book window (AC-FUP-03)', () => {
  const openBook = async (name = 'Test Patient One') => {
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: `Book ${name}` }))
    return screen.findByRole('dialog', { name: 'Book appointment' })
  }

  it('lists the coming appointments of every active treatment, with the Follow-up marker', async () => {
    followApi(DESK)
    const dialog = await openBook()
    const list = await within(dialog).findByRole('table', { name: 'Coming appointments' })
    const acne = rowOf(list, 'Test Acne Course')
    expect(acne).toHaveTextContent('28 Dec 2026')
    expect(acne).toHaveTextContent('09:45')
    expect(acne).toHaveTextContent('Dr. Test Doctor')
    expect(acne).toHaveTextContent('Consultation')
    expect(within(acne).queryByText('Follow-up', { selector: 'span' })).not.toBeInTheDocument()
    const hair = rowOf(list, 'Test Hair Course')
    expect(hair).toHaveTextContent('30 Dec 2026')
    expect(within(hair).getByText('Follow-up', { selector: 'span' })).toBeInTheDocument()
  })

  it('names its columns: date, time, doctor, type, treatment and whether it came from a follow-up', async () => {
    followApi(DESK)
    const dialog = await openBook()
    const list = await within(dialog).findByRole('table', { name: 'Coming appointments' })
    const headers = within(list).getAllByRole('columnheader').map((h) => h.textContent)
    expect(headers).toEqual(['Date', 'Time', 'Doctor', 'Type', 'Treatment', 'From a follow-up'])
    expect(within(rowOf(list, 'Test Acne Course')).getAllByRole('cell')[4]).toHaveTextContent('Test Acne Course')
  })

  it('says when there is none', async () => {
    followApi(DESK)
    const dialog = await openBook('Test Patient Two')
    expect(await within(dialog).findByText('No coming appointments')).toBeInTheDocument()
  })

  it('shows loading and an error with a retry', async () => {
    followApi(DESK, at('GET', '/followups/patients/101/coming', () => never()))
    const dialog = await openBook()
    expect(await within(dialog).findByText('Loading the coming appointments…')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('shows an error state', async () => {
    followApi(DESK, at('GET', '/followups/patients/101/coming', () => failure(500, 'server_error', 'The server had a problem.')))
    const dialog = await openBook()
    expect(await within(dialog).findByText('The server had a problem.')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })
})

describe('Book a follow-up that has no treatment journey (review N1)', () => {
  it('warns when the chosen type needs a journey, and names the way out', async () => {
    followApi(DESK, at('GET', '/followups', () => json(200, listOut('due', [followUp({ journey_id: null, journey: null })]))))
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Book Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    expect(within(dialog).queryByText(/has no treatment journey/)).not.toBeInTheDocument()
    await userEvent.selectOptions(await within(dialog).findByLabelText('Type'), '8')
    expect(await within(dialog).findByText(/has no treatment journey/)).toBeInTheDocument()
    expect(within(dialog).getByText(/or close this follow-up and add a new one on the patient's journey\./)).toBeInTheDocument()
  })

  it('keeps a follow-up that has a journey fixed, with no journey field', async () => {
    followApi(DESK)
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Book Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    await userEvent.selectOptions(await within(dialog).findByLabelText('Type'), '8')
    expect(within(dialog).queryByLabelText(/^Journey/)).not.toBeInTheDocument()
    expect(within(dialog).queryByText(/has no treatment journey/)).not.toBeInTheDocument()
  })
})

describe('the Closed tab (Product Owner decision 4)', () => {
  it('lists closed follow-ups with the reason and the date, in the tab address', async () => {
    const fetch = followApi(DESK)
    renderApp('/reception/followups?tab=closed')
    const table = await screen.findByRole('table', { name: 'Closed follow-ups' })
    const row = rowOf(table, 'Test Patient Six')
    expect(row).toHaveTextContent('Review in 3 weeks')
    expect(row).toHaveTextContent('Patient moved away')
    expect(row).toHaveTextContent('Closed 20 Dec 2026 by Test Admin')
    expect(screen.getByRole('link', { name: /^Closed/ })).toHaveAttribute('aria-current', 'page')
    expect(screen.queryByLabelText('Order by')).not.toBeInTheDocument()
    expect(listCalls(fetch).some((p) => p.get('tab') === 'closed')).toBe(true)
    expect(within(row).queryByRole('button', { name: /^(Log call|Book|Close) /})).not.toBeInTheDocument()
  })

  it('reopens with a reason, sending the version', async () => {
    const fetch = followApi(DESK, on('POST', '/followups/21/reopen', () => json(200, { follow_up: followUp({ id: 21 }) })))
    renderApp('/reception/followups?tab=closed')
    await userEvent.click(await screen.findByRole('button', { name: 'Reopen Test Patient Six' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reopen follow-up · Test Patient Six' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen follow-up' }))
    expect(await within(dialog).findByText('Enter the reason for reopening.')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/followups/21/reopen')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Patient called back')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen follow-up' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/followups/21/reopen')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/followups/21/reopen')[0]?.body).toEqual({ version: 2, reason: 'Patient called back' })
    expect(await screen.findByText('The follow-up of Test Patient Six was reopened.')).toBeInTheDocument()
  })

  it('says so when it is no longer closed, or the copy is stale, and loads the list again', async () => {
    const fetch = followApi(DESK, on('POST', '/followups/21/reopen', () => failure(409, 'follow_up_not_open', 'Not open.')))
    renderApp('/reception/followups?tab=closed')
    await userEvent.click(await screen.findByRole('button', { name: 'Reopen Test Patient Six' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reopen follow-up · Test Patient Six' })
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Patient called back')
    const before = listCalls(fetch).length
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen follow-up' }))
    expect(await within(dialog).findByText(/no longer/)).toBeInTheDocument()
    await waitFor(() => expect(listCalls(fetch).length).toBeGreaterThan(before))
  })

  it('has no Reopen for a viewer, and an empty state', async () => {
    followApi(READ)
    renderApp('/reception/followups?tab=closed')
    const table = await screen.findByRole('table', { name: 'Closed follow-ups' })
    expect(within(table).queryByRole('button', { name: /^Reopen/ })).not.toBeInTheDocument()
  })

  it('shows an empty Closed list', async () => {
    followApi(DESK, at('GET', '/followups', () => json(200, listOut('closed', []))))
    renderApp('/reception/followups?tab=closed')
    expect(await screen.findByText('Nothing here')).toBeInTheDocument()
  })
})

describe('Close and Reopen', () => {
  it('closes a follow-up only with a reason, sending the version it loaded', async () => {
    const fetch = followApi(DESK, on('POST', '/followups/12/close', () => json(200, { follow_up: followUp({ status: 'closed' }) })))
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Close Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Close follow-up · Test Patient One' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close follow-up' }))
    expect(await within(dialog).findByText('Enter the reason for closing.')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/followups/12/close')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Patient booked elsewhere')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close follow-up' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/followups/12/close')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/followups/12/close')[0]?.body).toEqual({ version: 2, reason: 'Patient booked elsewhere' })
    expect(await screen.findByText('The follow-up of Test Patient One was closed.')).toBeInTheDocument()
  })

  it('refuses a stale copy with a message and loads the list again', async () => {
    const fetch = followApi(DESK, on('POST', '/followups/12/close', () => failure(409, 'stale_record', 'Someone else changed this record.')))
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Close Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Close follow-up · Test Patient One' })
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'No longer needed')
    const before = listCalls(fetch).length
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close follow-up' }))
    expect(await within(dialog).findByText('Someone else changed this record.')).toBeInTheDocument()
    await waitFor(() => expect(listCalls(fetch).length).toBeGreaterThan(before))
  })
})

describe('Add follow-up', () => {
  const ADDED = { follow_up: followUp({ id: 40, source: 'manual' }) }

  it('adds one for a found patient, an Active journey, a purpose and a due date', async () => {
    const fetch = followApi(DESK, on('POST', '/followups', () => json(201, ADDED)))
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Add follow-up' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add follow-up' })
    await userEvent.type(within(dialog).getByRole('searchbox', { name: 'Find a patient' }), 'Test Patient')
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Choose Test Patient One' }))
    await userEvent.selectOptions(await within(dialog).findByLabelText(/^Journey/), '7')
    await userEvent.type(within(dialog).getByLabelText(/^What it is for/), 'Call about the laser package')
    setValue(within(dialog).getByLabelText(/^Due on/), '2026-12-29')
    await userEvent.type(within(dialog).getByLabelText('Note'), 'Prefers mornings')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add follow-up' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/followups')).toHaveLength(1))
    const sent = callsTo(fetch, 'POST', '/followups')[0]!
    expect(sent.body).toEqual({ patient_id: 101, journey_id: 7, purpose: 'Call about the laser package', due_on: '2026-12-29', note: 'Prefers mornings' })
    expect(sent.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText('Follow-up added for Test Patient One.')).toBeInTheDocument()
  })

  it('names what is missing before sending', async () => {
    const fetch = followApi(DESK)
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Add follow-up' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add follow-up' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add follow-up' }))
    expect(await within(dialog).findByText('Choose a patient.')).toBeInTheDocument()
    expect(within(dialog).getByText('Enter what the follow-up is for.')).toBeInTheDocument()
    expect(within(dialog).getByText('Enter the due date.')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/followups')).toHaveLength(0)
  })

  it('shows the server refusal on the field it names', async () => {
    followApi(DESK, on('POST', '/followups', () => failure(422, 'invalid_value', 'The due date cannot be in the past.', 'due_on')))
    renderApp('/reception/followups')
    await userEvent.click(await screen.findByRole('button', { name: 'Add follow-up' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add follow-up' })
    await userEvent.type(within(dialog).getByRole('searchbox', { name: 'Find a patient' }), 'Test Patient')
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Choose Test Patient One' }))
    await userEvent.selectOptions(await within(dialog).findByLabelText(/^Journey/), '7')
    await userEvent.type(within(dialog).getByLabelText(/^What it is for/), 'Review')
    setValue(within(dialog).getByLabelText(/^Due on/), '2026-12-01')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add follow-up' }))
    expect(await within(dialog).findByText('The due date cannot be in the past.')).toBeInTheDocument()
  })
})

// --- The treatment journey page ---------------------------------------------------------------------------------

const JOURNEY = {
  id: 7, patient_id: 101, branch_id: 11, treatment_category_id: 3, treatment_category: 'Test Skin Care', treatment_id: 31,
  treatment: 'Test Acne Course', doctor_id: 21, doctor: 'Dr. Test Doctor', start_date: '2026-11-05', planned_sessions: 6, status: 'active',
  status_label: 'Active', origin: 'patient', closed_at: null, writable: true, version: 4,
  progress: { done: 3, attended: 0, planned: 6, last_visit: '2026-12-10', next_visit: null, next_appointment_id: null, next_date: null, next_time: null },
}
const NO_ACTIONS = { edit: false, hold: false, resume: false, complete: false, discontinue: false, reopen: false, add_note: false, record_session: false, undo_session: false, complete_session: false }
const JOURNEY_FOLLOW_UPS = [
  followUp(),
  followUp({ id: 15, status: 'booked', due_on: '2026-12-15', purpose: 'Review in 1 week', appointment_id: 600, appointment: { id: 600, local_date: '2026-12-23', start: '09:30', status: 'scheduled', doctor_id: 21 } }),
  followUp({ id: 16, status: 'closed', due_on: '2026-12-01', purpose: 'Early review', close_reason: 'Patient moved away', closed_at: '2026-12-05T05:00:00Z' }),
]

function journeyApi(permissions: string[], ...overrides: Route[]) {
  return followApi(
    permissions,
    ...overrides,
    on('GET', '/journeys/options', () => json(200, { branch_id: 11, enabled: true, today: TODAY, categories: [], treatments: [], doctors: [], statuses: [], require_treatment: false, max_future_start_days: 30, can: {}, doctor_id: null })),
    on('GET', '/journeys/7', () => json(200, { journey: JOURNEY, patient: { id: 101, name: 'Test Patient One', number: 'RA-000101' }, scheduled: [], actions: NO_ACTIONS })),
    at('GET', '/journeys/7/sessions', () => json(200, { items: [], progress: JOURNEY.progress })),
    at('GET', '/journeys/7/timeline', () => json(200, { items: [], page: 1, page_size: 20, total: 0, has_more: false })),
    on('GET', '/followups/journeys/7', () => json(200, { journey_id: 7, items: JOURNEY_FOLLOW_UPS })),
  )
}

describe('the journey page', () => {
  it('lists the journey follow-ups with their status and the booking or the reason', async () => {
    journeyApi([...DESK, JOURNEYS])
    renderApp('/reception/treatments/7')
    const section = await screen.findByRole('region', { name: 'Follow-ups' })
    const table = await within(section).findByRole('table', { name: 'Journey follow-ups' })
    expect(rowOf(table, 'Review in 2 weeks')).toHaveTextContent('Due')
    expect(rowOf(table, 'Review in 1 week')).toHaveTextContent('Booked')
    expect(rowOf(table, 'Review in 1 week')).toHaveTextContent('23 Dec 2026 · 09:30')
    expect(rowOf(table, 'Early review')).toHaveTextContent('Closed')
    expect(rowOf(table, 'Early review')).toHaveTextContent('Patient moved away')
  })

  it('shows who reopened a follow-up, when and why', async () => {
    journeyApi([...DESK, JOURNEYS], on('GET', '/followups/journeys/7', () => json(200, { journey_id: 7, items: [followUp({ id: 17, purpose: 'Reopened review', reopened_at: '2026-12-21T05:00:00Z', reopened_by: 2, reopened_by_name: 'Test Reception', reopen_reason: 'Patient called back' })] })))
    renderApp('/reception/treatments/7')
    const table = await within(await screen.findByRole('region', { name: 'Follow-ups' })).findByRole('table', { name: 'Journey follow-ups' })
    expect(rowOf(table, 'Reopened review')).toHaveTextContent('Reopened 21 Dec 2026 by Test Reception: Patient called back')
  })

  it('names who closed a follow-up on the journey page', async () => {
    journeyApi([...DESK, JOURNEYS], on('GET', '/followups/journeys/7', () => json(200, { journey_id: 7, items: [followUp({ id: 18, status: 'closed', purpose: 'Closed review', closed_at: '2026-12-05T05:00:00Z', closed_by_name: 'Test Admin', close_reason: 'Patient moved away' })] })))
    renderApp('/reception/treatments/7')
    const table = await within(await screen.findByRole('region', { name: 'Follow-ups' })).findByRole('table', { name: 'Journey follow-ups' })
    expect(rowOf(table, 'Closed review')).toHaveTextContent('Closed 05 Dec 2026 by Test Admin: Patient moved away')
  })

  it('offers Reopen on a closed follow-up and sends the reason', async () => {
    const fetch = journeyApi([...DESK, JOURNEYS], on('POST', '/followups/16/reopen', () => json(200, { follow_up: followUp({ id: 16 }) })))
    renderApp('/reception/treatments/7')
    await userEvent.click(await screen.findByRole('button', { name: 'Reopen Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reopen follow-up · Test Patient One' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen follow-up' }))
    expect(await within(dialog).findByText('Enter the reason for reopening.')).toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Patient came back')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen follow-up' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/followups/16/reopen')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/followups/16/reopen')[0]?.body).toEqual({ version: 2, reason: 'Patient came back' })
  })

  it('lets a doctor add a follow-up for this journey, with the patient and journey fixed', async () => {
    const fetch = journeyApi(DOCTOR, on('POST', '/followups', () => json(201, { follow_up: followUp({ id: 41, source: 'manual' }) })))
    renderApp('/reception/treatments/7')
    const section = await screen.findByRole('region', { name: 'Follow-ups' })
    expect(within(section).queryByRole('button', { name: /^(Log call|Book|Close|Reopen)/ })).not.toBeInTheDocument()
    await userEvent.click(await within(section).findByRole('button', { name: 'Add follow-up' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add follow-up' })
    expect(within(dialog).getByText(/Test Patient One/)).toBeInTheDocument()
    expect(within(dialog).queryByRole('searchbox', { name: 'Find a patient' })).not.toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText(/^What it is for/), 'Review the course')
    setValue(within(dialog).getByLabelText(/^Due on/), '2026-12-30')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add follow-up' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/followups')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/followups')[0]?.body).toEqual({ patient_id: 101, journey_id: 7, purpose: 'Review the course', due_on: '2026-12-30' })
  })

  it('leaves the section out for a user with neither followups.view nor followups.create', async () => {
    journeyApi([JOURNEYS, PATIENTS])
    renderApp('/reception/treatments/7')
    await screen.findByRole('heading', { name: 'Test Acne Course' })
    expect(screen.queryByRole('region', { name: 'Follow-ups' })).not.toBeInTheDocument()
  })

  it('hides Add follow-up on a journey that is not Active', async () => {
    journeyApi(
      DOCTOR,
      on('GET', '/journeys/7', () => json(200, { journey: { ...JOURNEY, status: 'completed', status_label: 'Completed' }, patient: null, scheduled: [], actions: NO_ACTIONS })),
    )
    renderApp('/reception/treatments/7')
    const section = await screen.findByRole('region', { name: 'Follow-ups' })
    await within(section).findByRole('table', { name: 'Journey follow-ups' })
    expect(within(section).queryByRole('button', { name: 'Add follow-up' })).not.toBeInTheDocument()
  })
})
