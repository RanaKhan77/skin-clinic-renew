import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { visibleMenu } from '../../components/layout/menu'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-09-T6 (Master PRD F-09-T05 print page, F-09-T06; PRD #78 req. 1, 2, 5 to 12, 15; AC-CON-02 to AC-CON-04, AC-VOI-01):
// Doctor › My patients, Doctor › Consultation (journeys, every section, Save draft, Submit, read-only, Reopen, versions),
// the case sheet print page and the journey view's Consultations section. The server checks every rule; the screens ask
// and show the refusal on the item it names. Invented data only.

const VIEW = 'consultations.view'
const WRITE = 'consultations.write'
const AMEND = 'consultations.amend'
const DOCTOR = [VIEW, WRITE, AMEND, 'patients.view', 'journeys.view', 'journeys.create', 'assessments.view', 'assessments.fill']

const failure = (status: number, code: string, message: string, field: string | null = null, details?: unknown) =>
  json(status, { error: { code, message, field, request_id: 'r1', ...(details ? { details } : {}) } })
const signedIn = (permissions: string[]): Route => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
const never = (): Response => new Promise<Response>(() => {}) as unknown as Response
const at =
  (method: string, path: string, answer: (init: RequestInit, url: string) => Response): Route =>
  (url, init) =>
    (init.method ?? 'GET') === method && (url === `/api/v1${path}` || url.startsWith(`/api/v1${path}?`)) ? answer(init, url) : undefined

// ---------------------------------------------------------------------------------------------------------------------
// The queue

const waitingRow = {
  visit_id: 501, visit_number: 'OP-0001', patient_id: 101, patient_number: 'RA-000101', full_name: 'Test Patient One',
  arrived_at: '2026-12-20T04:30:00Z', arrival_time: '10:00', waiting_minutes: 25, journeys: [{ id: 301, label: 'Test Acne Peel' }],
  assessment_done: false, consultation_id: null, status: 'waiting',
}
const progressRow = {
  ...waitingRow, visit_id: 502, visit_number: 'OP-0002', patient_id: 102, patient_number: 'RA-000102', full_name: 'Test Patient Two',
  arrival_time: '10:20', waiting_minutes: null, journeys: [], assessment_done: true, consultation_id: 61, status: 'in_consultation',
}
const doneRow = {
  ...progressRow, visit_id: 503, visit_number: 'OP-0003', patient_id: 103, patient_number: 'RA-000103', full_name: 'Test Patient Three',
  arrival_time: '09:30', consultation_id: 62, status: 'done',
}
const laterRow = {
  appointment_id: 801, patient_id: 104, patient_number: 'RA-000104', full_name: 'Test Patient Four', time: '15:30', journey_id: null, journey: null,
}
const QUEUE = {
  linked_doctor: { id: 21, name: 'Dr. Test Doctor' }, branch_id: 11, today: '2026-12-20', items: [waitingRow, progressRow, doneRow], later_today: [laterRow],
  counts: { waiting: 1, in_consultation: 1, done: 1, later_today: 1, longest_wait: 25 },
}
const EMPTY_QUEUE = { ...QUEUE, items: [], later_today: [], counts: { waiting: 0, in_consultation: 0, done: 0, later_today: 0, longest_wait: null } }

// ---------------------------------------------------------------------------------------------------------------------
// The consultation

const DETAILS = {
  id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', mobile: '+919000000001', alternate_phone: null,
  date_of_birth: '1990-05-01', dob_is_estimated: false, age: 36, gender_id: 1, gender: 'Female', email: null, address: '1 Test Lane',
  country_id: 1, country: 'India', notes: null, enquiry_source_id: 5, enquiry_source: 'Walk-in', referral_agent_id: null,
  referral_agent: null, referred_by: null, first_visit_date: '2026-11-01', registered_at: '2026-11-01T04:00:00Z', branch_id: 11,
  is_active: true, version: 3, opening_balance: null, closed_into: null, closed_at: null, closed_by: null, closed_reason: null,
  closed_records: [], documents: [],
}
const OPTIONS = {
  clinical_fields: [
    { id: 5, label: 'Weight', unit: 'kg', field_type: 'number', normal_range: null, required: false },
    { id: 6, label: 'BP', unit: 'mmHg', field_type: 'text', normal_range: null, required: false },
  ],
  diagnosis_keywords: [{ id: 71, name: 'Test Acne' }, { id: 72, name: 'Test Melasma' }],
  investigations: [{ id: 61, name: 'Test CBC' }, { id: 62, name: 'Test Thyroid' }],
  procedures: [{ id: 41, name: 'Test Peel', default_sessions: 3 }, { id: 42, name: 'Test Laser', default_sessions: null }],
  units: [{ id: 81, name: 'Test Tablet' }, { id: 82, name: 'Test Tube' }],
  follow_up_kinds: ['date', 'interval', 'not_required'], follow_up_units: ['days', 'weeks', 'months'],
  journeys_enabled: true, today: '2026-12-20', can: { write: true, add_keyword: true },
}
const ACNE = { journey_id: 301, label: 'Test Acne Peel', doctor: 'Dr. Test Doctor', started_here: false }
const HAIR = { journey_id: 302, label: 'Test Hair Therapy', doctor: 'Dr. Test Other', started_here: false }
const noContent = { journeys: [ACNE], vitals: [], diagnoses: [], procedures: [], prescription: null, investigations: [], follow_up: null, billing_comment: null, allergies: 'Invented allergy' }

type Over = { consultation?: Record<string, unknown>; shown?: Record<string, unknown>; content?: Record<string, unknown>; notes?: Record<string, unknown>; versions?: unknown[] }
const consult = (over: Over = {}) => ({
  consultation: {
    id: 61, patient_id: 101, visit_id: 501, branch_id: 11, doctor_id: 21, doctor: 'Dr. Test Doctor', consulted_on: '2026-12-20', status: 'draft',
    submitted_version: 0, version: 3, journeys_enabled: true, journeys: [ACNE], linkable_journeys: [{ id: 302, label: 'Test Hair Therapy', doctor: 'Dr. Test Other' }],
    can: { edit: true, reopen: false, start_journey: true, print: false }, ...over.consultation,
  },
  shown: { source: 'live', number: null, ...over.shown },
  content: { ...noContent, ...over.content },
  notes: over.notes ?? {},
  versions: over.versions ?? [],
})
const note = (number: number, text: string, reviewed = false) => ({ number, text, source: 'typed', reviewed, saved_at: '2026-12-20T05:00:00Z' })
const submittedVersions = [
  { number: 2, submitted_by: 5, submitted_by_name: 'Test Doctor', submitted_at: '2026-12-20T07:00:00Z', reopen_reason: 'Invented reason to add a medicine', reopened_by: 5, reopened_by_name: 'Test Doctor', reopened_at: '2026-12-20T06:30:00Z' },
  { number: 1, submitted_by: 5, submitted_by_name: 'Test Doctor', submitted_at: '2026-12-20T05:30:00Z', reopen_reason: null, reopened_by: null, reopened_by_name: null, reopened_at: null },
]
const FULL_CONTENT = {
  journeys: [ACNE, HAIR],
  vitals: [{ id: 1, clinical_field_id: 5, label: 'Weight', unit: 'kg', value_number: '58.500', value_text: null }],
  diagnoses: [
    { id: 7, diagnosis_keyword_id: 71, keyword: 'Test Acne', text: null, journey_id: 301 },
    { id: 8, diagnosis_keyword_id: null, keyword: null, text: 'Invented free diagnosis', journey_id: 302 },
  ],
  procedures: [
    { id: 11, procedure_master_id: 41, procedure: 'Test Peel', journey_id: 301, instructions: 'Invented patch test', planned_sessions: 3, planned_on: null, planned_time: null, acted_on_at: '2026-12-20T06:00:00Z', acted_on_kind: 'confirmed' },
  ],
  prescription: {
    id: 21, text: 'Invented prescription text',
    lines: [{ id: 31, medicine_id: 91, medicine: 'Test Paracetamol', unit_id: 81, unit: 'Test Tablet', dosage: '1 tab', days: 5, remarks: 'after food', journey_id: 301, acted_on_at: null, acted_on_kind: null }],
  },
  investigations: [{ id: 41, investigation_id: 61, investigation: 'Test CBC', journey_id: 302, remarks: null }],
  follow_up: { id: 51, kind: 'date', due_on: '2027-01-10', interval_count: null, interval_unit: null, journey_id: 301 },
  billing_comment: 'Invented desk note', allergies: 'Invented allergy',
}
const SUBMITTED = consult({
  consultation: { status: 'submitted', submitted_version: 1, version: 5, can: { edit: false, reopen: true, start_journey: false, print: true }, linkable_journeys: [] },
  shown: { source: 'live', number: null },
  content: FULL_CONTENT,
  notes: { complaints: note(1, 'Invented complaint text'), findings: note(2, 'Invented findings text', true) },
  versions: [submittedVersions[1]],
})
const EARLIER = {
  items: [{ id: 55, consulted_on: '2026-12-01', branch_id: 11, doctor_id: 21, doctor: 'Dr. Test Doctor', status: 'submitted', number: 1, journeys: [{ journey_id: 301, label: 'Test Acne Peel' }], diagnoses: ['Test Acne'] }],
  page: 1, page_size: 20, total: 1, has_more: false,
}
const JOURNEY = {
  id: 301, patient_id: 101, branch_id: 11, treatment_category_id: 1, treatment_category: 'Test Skin', treatment_id: 41, treatment: 'Test Acne Peel', doctor_id: 21, doctor: 'Dr. Test Doctor',
  start_date: '2026-11-01', planned_sessions: 6, status: 'active', status_label: 'Active', origin: 'patient', closed_at: null, writable: true, version: 1,
  progress: { done: 2, attended: 0, planned: 6, last_visit: '2026-12-01', next_visit: null, next_appointment_id: null, next_date: null, next_time: null },
}
const PANEL_NOT_DONE = {
  patient_id: 101, branch_id: 11, today: '2026-12-20', patient_open: true,
  visits: [{ visit_id: 501, visit_number: 'OP-0001', visited_at: '2026-12-20T04:30:00Z', doctor_id: 21, doctor: 'Dr. Test Doctor', status: 'not_done', assessment: null, can_fill: true }],
  latest: null, suggest_update: false, can: { 'assessments.fill': true }, items: [], total: 0, page: 1, page_size: 20,
}
const JOURNEY_OPTIONS = {
  branch_id: 11, enabled: true, today: '2026-12-20', categories: [{ id: 1, name: 'Test Skin', default_sessions: null }],
  treatments: [{ id: 41, name: 'Test Acne Peel', treatment_category_id: 1, default_sessions: 6 }], doctors: [{ id: 21, name: 'Dr. Test Doctor' }],
  statuses: [], require_treatment: false, max_future_start_days: 30, can: {}, doctor_id: 21,
}

/** Every read of the consultation screen, with what a test overrides first. */
function consultApi(permissions: string[], data: ReturnType<typeof consult> = consult(), ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/consultations/61', () => json(200, data)),
    on('GET', '/consultations/options', () => json(200, OPTIONS)),
    on('GET', '/patients/101', () => json(200, DETAILS)),
    at('GET', '/patients/101/consultations', () => json(200, EARLIER)),
    on('GET', '/patients/101/journeys', () => json(200, { items: [JOURNEY] })),
    at('GET', '/patients/101/assessments', () => json(200, PANEL_NOT_DONE)),
    on('GET', '/journeys/options', () => json(200, JOURNEY_OPTIONS)),
  )
}
const openConsultation = async (path = '/doctor/consultations/61') => {
  const view = renderApp(path)
  await screen.findByRole('heading', { name: 'Consultation · Test Patient One' })
  return view
}
const section = (name: string) => screen.getByRole('region', { name })

beforeEach(() => {
  vi.spyOn(window, 'print').mockImplementation(() => {})
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

// These two fill most of the long form key by key; on a busy PC a full run takes longer than the default 5 s (no assertion is relaxed).
const SLOW_FORM = 30_000

describe('Doctor › My patients (PRD #78 req. 1; REQ-CON-001)', () => {
  it('lists the sections with counts, arrival times, waiting minutes, journeys and what each row may do', async () => {
    fakeFetch(signedIn([VIEW, WRITE]), on('GET', '/consultations/queue', () => json(200, QUEUE)))
    renderApp('/doctor/patients')
    expect(await screen.findByRole('heading', { name: 'My patients' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Waiting: 1' })).toHaveTextContent('Longest 25 min')
    expect(screen.getByRole('group', { name: 'In consultation: 1' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Seen today: 1' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Later today: 1' })).toBeInTheDocument()

    const waiting = section('Waiting')
    expect(waiting).toHaveTextContent('Test Patient One')
    expect(waiting).toHaveTextContent('RA-000101')
    expect(waiting).toHaveTextContent('OP-0001')
    expect(waiting).toHaveTextContent('10:00')
    expect(waiting).toHaveTextContent('Waiting 25 min')
    expect(waiting).toHaveTextContent('Test Acne Peel')
    expect(waiting).toHaveTextContent('Assessment not done')
    expect(within(waiting).getByRole('button', { name: 'Start consultation' })).toBeInTheDocument()

    const progress = section('In consultation')
    expect(progress).toHaveTextContent('Test Patient Two')
    expect(progress).not.toHaveTextContent('Assessment not done')
    expect(within(progress).getByRole('button', { name: 'Continue' })).toBeInTheDocument()

    const seen = section('Seen today')
    expect(seen).toHaveTextContent('Test Patient Three')
    expect(within(seen).getByRole('button', { name: 'Open' })).toBeInTheDocument()

    const later = section('Later today')
    expect(later).toHaveTextContent('Test Patient Four')
    expect(later).toHaveTextContent('15:30')
    expect(within(later).queryByRole('button')).not.toBeInTheDocument()
  })

  it('Start consultation posts the visit with a request id and opens the consultation', async () => {
    const api = consultApi(DOCTOR, consult(), at('GET', '/consultations/queue', () => json(200, QUEUE)), at('POST', '/consultations', () => json(201, { consultation: { id: 61, version: 1, status: 'draft' }, created: true })))
    renderApp('/doctor/patients')
    await userEvent.click(await within(await screen.findByRole('region', { name: 'Waiting' })).findByRole('button', { name: 'Start consultation' }))
    expect(await screen.findByRole('heading', { name: 'Consultation · Test Patient One' })).toBeInTheDocument()
    const calls = callsTo(api, 'POST', '/consultations')
    expect(calls).toHaveLength(1)
    expect(calls[0]!.body).toEqual({ visit_id: 501 })
    expect(calls[0]!.headers['Idempotency-Key']).toBeTruthy()
  })

  it('Continue and Open go to the consultation without starting one', async () => {
    const api = consultApi(DOCTOR, consult(), at('GET', '/consultations/queue', () => json(200, QUEUE)))
    renderApp('/doctor/patients')
    await userEvent.click(await within(await screen.findByRole('region', { name: 'In consultation' })).findByRole('button', { name: 'Continue' }))
    await waitFor(() => expect(callsTo(api, 'GET', '/consultations/61')).not.toHaveLength(0))
    expect(callsTo(api, 'POST', '/consultations')).toHaveLength(0)
  })

  it('shows the server refusal of a start on the row', async () => {
    fakeFetch(
      signedIn([VIEW, WRITE]),
      on('GET', '/consultations/queue', () => json(200, QUEUE)),
      on('POST', '/consultations', () => failure(409, 'visit_not_today', 'A consultation is started on the patient’s visit today at this branch.', 'visit_id')),
    )
    renderApp('/doctor/patients')
    await userEvent.click(await within(await screen.findByRole('region', { name: 'Waiting' })).findByRole('button', { name: 'Start consultation' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('A consultation is started on the patient’s visit today at this branch.')
  })

  it('shows loading, then the empty states', async () => {
    fakeFetch(signedIn([VIEW, WRITE]), on('GET', '/consultations/queue', () => never()))
    renderApp('/doctor/patients')
    expect(await screen.findByText('Loading your patients…')).toBeInTheDocument()
    vi.unstubAllGlobals()
    fakeFetch(signedIn([VIEW, WRITE]), on('GET', '/consultations/queue', () => json(200, EMPTY_QUEUE)))
    renderApp('/doctor/patients')
    expect(await screen.findByText('No one waiting')).toBeInTheDocument()
    expect(screen.getByText('No consultation in progress')).toBeInTheDocument()
    expect(screen.getByText('No one seen yet')).toBeInTheDocument()
    expect(screen.getByText('No one booked for later today')).toBeInTheDocument()
  })

  it('shows an error with Try again', async () => {
    let fail = true
    fakeFetch(
      signedIn([VIEW, WRITE]),
      on('GET', '/consultations/queue', () => (fail ? failure(500, 'server_error', 'The server had a problem.') : json(200, QUEUE))),
    )
    renderApp('/doctor/patients')
    expect(await screen.findByText('The server had a problem.')).toBeInTheDocument()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('region', { name: 'Waiting' })).toBeInTheDocument()
  })

  it('explains a user with no linked doctor', async () => {
    fakeFetch(signedIn([VIEW, WRITE]), on('GET', '/consultations/queue', () => json(200, { ...EMPTY_QUEUE, linked_doctor: null })))
    renderApp('/doctor/patients')
    expect(await screen.findByText(/not linked to a doctor/)).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Waiting' })).not.toBeInTheDocument()
  })

  it('is in the menu only with consultations.write, and the route is not found without it', async () => {
    const labels = (can: (p: string) => boolean) => visibleMenu(can, false).flatMap((g) => g.items.map((i) => i.label))
    expect(labels((p) => p === WRITE)).toContain('My patients')
    expect(labels((p) => p === VIEW)).not.toContain('My patients')
    fakeFetch(signedIn([VIEW]))
    renderApp('/doctor/patients')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
  })
})

describe('Doctor › Consultation: the profile (PRD #78 req. 2; REQ-CON-002, D-06)', () => {
  it('shows the patient, the assessment with Fill assessment, the treatments and the earlier consultations', async () => {
    consultApi(DOCTOR)
    await openConsultation()
    expect(section('Patient')).toHaveTextContent('RA-000101')
    expect(section('Patient')).toHaveTextContent('36 years')
    expect(await screen.findByText('Assessment not done')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Fill assessment' })).toBeInTheDocument()
    expect(await within(section('Treatments')).findByRole('button', { name: 'Open Test Acne Peel' })).toBeInTheDocument()
    const earlier = section('Previous consultations')
    expect(await within(earlier).findByText('01 Dec 2026')).toBeInTheDocument()
    expect(earlier).toHaveTextContent('Dr. Test Doctor')
    expect(earlier).toHaveTextContent('Test Acne Peel')
    expect(earlier).toHaveTextContent('Test Acne')
  })

  it('filters the earlier consultations by journey', async () => {
    const api = consultApi(DOCTOR)
    await openConsultation()
    await userEvent.selectOptions(await screen.findByLabelText('Filter by journey'), 'Test Acne Peel')
    await waitFor(() => expect(api.mock.calls.some(([u]) => String(u).includes('/patients/101/consultations') && String(u).includes('journey_id=301'))).toBe(true))
  })

  it('shows an error for the earlier consultations without blocking the form', async () => {
    consultApi(DOCTOR, consult(), at('GET', '/patients/101/consultations', () => failure(500, 'server_error', 'The server had a problem.')))
    await openConsultation()
    expect(await within(section('Previous consultations')).findByText('The server had a problem.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save draft' })).toBeInTheDocument()
  })

  it('shows loading, and an error for a consultation that cannot be read', async () => {
    fakeFetch(signedIn(DOCTOR), on('GET', '/consultations/61', () => never()), on('GET', '/consultations/options', () => never()))
    renderApp('/doctor/consultations/61')
    expect(await screen.findByText('Loading the consultation…')).toBeInTheDocument()
    vi.unstubAllGlobals()
    fakeFetch(signedIn(DOCTOR), on('GET', '/consultations/61', () => failure(404, 'not_found', 'Record not found.')), on('GET', '/consultations/options', () => json(200, OPTIONS)))
    renderApp('/doctor/consultations/61')
    expect(await screen.findByText('Record not found.')).toBeInTheDocument()
  })
})

describe('Doctor › Consultation: journeys (PRD #78 req. 5; AC-CON-02, decision 6)', () => {
  it('shows the linked journeys and links another Active journey of the patient', async () => {
    const api = consultApi(DOCTOR, consult(), at('POST', '/consultations/61/journeys', () => json(201, { consultation: { id: 61, version: 4 }, journey_id: 302 })))
    await openConsultation()
    const journeys = section('Journeys')
    expect(journeys).toHaveTextContent('Test Acne Peel')
    await userEvent.selectOptions(within(journeys).getByLabelText('Add an Active journey'), '302')
    await userEvent.click(within(journeys).getByRole('button', { name: 'Add journey' }))
    await waitFor(() => expect(callsTo(api, 'POST', '/consultations/61/journeys')).toHaveLength(1))
    expect(callsTo(api, 'POST', '/consultations/61/journeys')[0]!.body).toEqual({ journey_id: 302, version: 3 })
  })

  it('unlinks a journey with the consultation’s version', async () => {
    const api = consultApi(DOCTOR, consult(), at('POST', '/consultations/61/journeys/301/unlink', () => json(200, { consultation: { id: 61, version: 4 } })))
    await openConsultation()
    await userEvent.click(within(section('Journeys')).getByRole('button', { name: 'Unlink Test Acne Peel' }))
    await waitFor(() => expect(callsTo(api, 'POST', '/consultations/61/journeys/301/unlink')).toHaveLength(1))
    expect(callsTo(api, 'POST', '/consultations/61/journeys/301/unlink')[0]!.body).toEqual({ version: 3 })
  })

  it('shows a journey the server refuses to unlink on the section', async () => {
    consultApi(DOCTOR, consult(), at('POST', '/consultations/61/journeys/301/unlink', () => failure(409, 'journey_has_items', 'Remove the items of this journey first.', 'journey_id')))
    await openConsultation()
    await userEvent.click(within(section('Journeys')).getByRole('button', { name: 'Unlink Test Acne Peel' }))
    expect(await within(section('Journeys')).findByText('Remove the items of this journey first.')).toBeInTheDocument()
  })

  it('starts a journey from the consultation through the consultation route, without the patient', async () => {
    const api = consultApi(
      DOCTOR, consult(),
      at('POST', '/consultations/61/journeys/start', () => json(201, { consultation: { id: 61, version: 4 }, journey: { id: 303 } })),
    )
    await openConsultation()
    await userEvent.click(within(section('Journeys')).getByRole('button', { name: 'Start journey' }))
    const dialog = await screen.findByRole('dialog', { name: 'Start journey' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Category/), 'Test Skin')
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Treatment/), 'Test Acne Peel')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Start journey' }))
    await waitFor(() => expect(callsTo(api, 'POST', '/consultations/61/journeys/start')).toHaveLength(1))
    const call = callsTo(api, 'POST', '/consultations/61/journeys/start')[0]!
    expect(call.body).toMatchObject({ treatment_category_id: 1, treatment_id: 41, doctor_id: 21, version: 3 })
    expect(call.body).not.toHaveProperty('patient_id')
    expect(call.headers['Idempotency-Key']).toBeTruthy()
    expect(callsTo(api, 'POST', '/journeys')).toHaveLength(0)
  })

  it('offers Start journey only when the server says the user may', async () => {
    consultApi(DOCTOR, consult({ consultation: { can: { edit: true, reopen: false, start_journey: false, print: false } } }))
    await openConsultation()
    expect(within(section('Journeys')).queryByRole('button', { name: 'Start journey' })).not.toBeInTheDocument()
  })

  it('hides the journey section when journeys are switched off', async () => {
    consultApi(DOCTOR, consult({ consultation: { journeys_enabled: false, journeys: [], linkable_journeys: [] }, content: { journeys: [] } }))
    await openConsultation()
    expect(screen.queryByRole('region', { name: 'Journeys' })).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/^Journey for /)).not.toBeInTheDocument()
  })
})

describe('Doctor › Consultation: the clinical sections and Save draft (PRD #78 req. 4, 6 to 9; REQ-CON-003 to 007)', () => {
  it('records every part under the linked journey and sends the whole draft with the version it loaded', async () => {
    const api = consultApi(
      DOCTOR, consult({ content: { billing_comment: null } }),
      at('PUT', '/consultations/61', () => json(200, { id: 61, version: 4 })),
      at('POST', '/consultations/medicines/search', () => json(200, { medicines: [{ id: 91, name: 'Test Paracetamol', item_code: 'TP1', unit_id: 81, unit: 'Test Tablet', dosage: '1 tab', days: 5 }] })),
    )
    await openConsultation()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Weight (kg)'), '58.5')
    await user.type(screen.getByLabelText('BP (mmHg)'), '120/80')
    await user.click(within(screen.getByRole('group', { name: 'Diagnosis' })).getByRole('button', { name: 'Test Acne' }))
    await user.selectOptions(screen.getByLabelText('Procedure'), 'Test Peel')
    await user.click(screen.getByRole('button', { name: 'Add procedure' }))
    await user.type(screen.getByLabelText('Instructions for Test Peel'), 'Patch test first')
    expect(screen.getByLabelText('Sessions for Test Peel')).toHaveValue(3)
    await user.type(screen.getByLabelText('Search medicine'), 'para')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await user.click(await screen.findByRole('button', { name: 'Add Test Paracetamol' }))
    expect(screen.getByLabelText('Unit for Test Paracetamol')).toHaveValue('81')
    expect(screen.getByLabelText('Dosage for Test Paracetamol')).toHaveValue('1 tab')
    expect(screen.getByLabelText('Days for Test Paracetamol')).toHaveValue(5)
    await user.type(screen.getByLabelText('Remarks for Test Paracetamol'), 'after food')
    await user.click(within(screen.getByRole('group', { name: 'Investigations' })).getByRole('button', { name: 'Test CBC' }))
    await user.selectOptions(screen.getByLabelText('Follow-up'), 'After an interval')
    await user.type(screen.getByLabelText('Interval'), '2')
    await user.selectOptions(screen.getByLabelText('Interval unit'), 'weeks')
    await user.type(screen.getByLabelText('Note for the desk (billing)'), 'Invented desk note')
    await user.click(screen.getByRole('button', { name: 'Save draft' }))
    await waitFor(() => expect(callsTo(api, 'PUT', '/consultations/61')).toHaveLength(1))
    const call = callsTo(api, 'PUT', '/consultations/61')[0]!
    expect(call.headers['Idempotency-Key']).toBeTruthy()
    expect(call.body).toEqual({
      version: 3,
      vitals: [{ clinical_field_id: 5, value_number: 58.5 }, { clinical_field_id: 6, value_text: '120/80' }],
      diagnoses: [{ diagnosis_keyword_id: 71, text: null, journey_id: 301 }],
      procedures: [{ procedure_master_id: 41, instructions: 'Patch test first', planned_sessions: 3, planned_on: null, planned_time: null, journey_id: 301 }],
      prescription: { text: null, lines: [{ medicine_id: 91, unit_id: 81, dosage: '1 tab', days: 5, remarks: 'after food', journey_id: 301 }] },
      investigations: [{ investigation_id: 61, remarks: null, journey_id: 301 }],
      follow_up: { kind: 'interval', due_on: null, interval_count: 2, interval_unit: 'weeks', journey_id: 301 },
      billing_comment: 'Invented desk note',
      allergies: 'Invented allergy',
    })
    expect(await screen.findByText('Draft saved.')).toBeInTheDocument()
  }, SLOW_FORM)

  it('sends the ids of the items already recorded and keeps an acted-on item from being removed or changed', async () => {
    const api = consultApi(
      DOCTOR,
      consult({
        consultation: { status: 'reopened', submitted_version: 1, linkable_journeys: [] },
        content: FULL_CONTENT,
        versions: [submittedVersions[1]],
      }),
      at('PUT', '/consultations/61', () => json(200, { id: 61, version: 6 })),
    )
    await openConsultation()
    // The procedure was confirmed by reception: it can be edited in its free text only.
    expect(screen.getByText('Confirmed by reception')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Remove Test Peel' })).not.toBeInTheDocument()
    expect(screen.getByLabelText('Sessions for Test Peel')).toBeDisabled()
    expect(screen.getByLabelText('Journey for Test Peel')).toBeDisabled()
    expect(screen.getByLabelText('Instructions for Test Peel')).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Remove Test Paracetamol' })).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Instructions for Test Peel'), ' and a review')
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    await waitFor(() => expect(callsTo(api, 'PUT', '/consultations/61')).toHaveLength(1))
    const body = callsTo(api, 'PUT', '/consultations/61')[0]!.body as Record<string, any>
    expect(body.procedures).toEqual([{ id: 11, procedure_master_id: 41, instructions: 'Invented patch test and a review', planned_sessions: 3, planned_on: null, planned_time: null, journey_id: 301 }])
    expect(body.diagnoses).toEqual([
      { id: 7, diagnosis_keyword_id: 71, text: null, journey_id: 301 },
      { id: 8, diagnosis_keyword_id: null, text: 'Invented free diagnosis', journey_id: 302 },
    ])
    expect(body.prescription.lines).toEqual([{ id: 31, medicine_id: 91, unit_id: 81, dosage: '1 tab', days: 5, remarks: 'after food', journey_id: 301 }])
    expect(body.investigations).toEqual([{ id: 41, investigation_id: 61, remarks: null, journey_id: 302 }])
    expect(body.follow_up).toEqual({ kind: 'date', due_on: '2027-01-10', interval_count: null, interval_unit: null, journey_id: 301 })
    expect(body.vitals).toEqual([{ clinical_field_id: 5, value_number: 58.5 }])
  }, SLOW_FORM)

  it('leaves an item out of the next save when it is removed', async () => {
    const api = consultApi(
      DOCTOR,
      consult({ consultation: { status: 'reopened', submitted_version: 1 }, content: FULL_CONTENT }),
      at('PUT', '/consultations/61', () => json(200, { id: 61, version: 6 })),
    )
    await openConsultation()
    await userEvent.click(screen.getByRole('button', { name: 'Remove Test Paracetamol' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    await waitFor(() => expect(callsTo(api, 'PUT', '/consultations/61')).toHaveLength(1))
    const body = callsTo(api, 'PUT', '/consultations/61')[0]!.body as Record<string, any>
    expect(body.prescription.lines).toEqual([])
    expect(body.prescription.text).toBe('Invented prescription text')
  })

  it('asks for the journey of each item when two journeys are linked, and fills it in when there is one', async () => {
    consultApi(DOCTOR, consult({ content: { journeys: [ACNE, HAIR] }, consultation: { journeys: [ACNE, HAIR] } }))
    const view = await openConsultation()
    await userEvent.selectOptions(screen.getByLabelText('Procedure'), 'Test Peel')
    await userEvent.click(screen.getByRole('button', { name: 'Add procedure' }))
    const choose = screen.getByLabelText('Journey for Test Peel')
    expect(within(choose).getAllByRole('option').map((o) => o.textContent)).toEqual(['Choose the journey', 'Test Acne Peel', 'Test Hair Therapy'])
    expect(choose).toHaveValue('')
    view.unmount()
    vi.unstubAllGlobals()
    consultApi(DOCTOR)
    await openConsultation()
    await userEvent.selectOptions(screen.getByLabelText('Procedure'), 'Test Peel')
    await userEvent.click(screen.getByRole('button', { name: 'Add procedure' }))
    expect(screen.queryByLabelText('Journey for Test Peel')).not.toBeInTheDocument()
  })

  it('shows the server refusal on the item it names', async () => {
    consultApi(
      DOCTOR, consult({ content: { journeys: [ACNE, HAIR] }, consultation: { journeys: [ACNE, HAIR] } }),
      at('PUT', '/consultations/61', () => failure(422, 'journey_required', 'Choose the journey this item belongs to.', 'procedures.0.journey_id')),
    )
    await openConsultation()
    await userEvent.selectOptions(screen.getByLabelText('Procedure'), 'Test Peel')
    await userEvent.click(screen.getByRole('button', { name: 'Add procedure' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    const row = await screen.findByRole('listitem', { name: 'Test Peel' })
    expect(within(row).getByRole('alert')).toHaveTextContent('Choose the journey this item belongs to.')
  })

  it('shows a stale copy as a refusal with Reload', async () => {
    const api = consultApi(DOCTOR, consult(), at('PUT', '/consultations/61', () => failure(409, 'stale_record', 'This record was changed by someone else. Reload it.')))
    await openConsultation()
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    expect(await screen.findByText('This record was changed by someone else. Reload it.')).toBeInTheDocument()
    const reads = callsTo(api, 'GET', '/consultations/61').length
    await userEvent.click(screen.getByRole('button', { name: 'Reload the consultation' }))
    await waitFor(() => expect(callsTo(api, 'GET', '/consultations/61').length).toBeGreaterThan(reads))
  })

  it('adds a diagnosis keyword inline, offers it as a chip and selects it (AC-CON-04)', async () => {
    const api = consultApi(DOCTOR, consult(), at('POST', '/consultations/diagnosis-keywords', () => json(201, { keyword: { id: 73, name: 'Test Rosacea' }, created: true })))
    await openConsultation()
    const group = screen.getByRole('group', { name: 'Diagnosis' })
    expect(within(group).queryByRole('button', { name: 'Test Rosacea' })).not.toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('New diagnosis keyword'), 'Test Rosacea')
    await userEvent.click(screen.getByRole('button', { name: 'Add keyword' }))
    const chip = await within(screen.getByRole('group', { name: 'Diagnosis' })).findByRole('button', { name: 'Test Rosacea' })
    expect(chip).toHaveAttribute('aria-pressed', 'true')
    const call = callsTo(api, 'POST', '/consultations/diagnosis-keywords')[0]!
    expect(call.body).toEqual({ name: 'Test Rosacea' })
    expect(call.headers['Idempotency-Key']).toBeTruthy()
  })

  it('shows the refusal of an inactive keyword on the keyword field', async () => {
    consultApi(DOCTOR, consult(), at('POST', '/consultations/diagnosis-keywords', () => failure(409, 'value_inactive', 'This keyword exists but is no longer in use.', 'name')))
    await openConsultation()
    await userEvent.type(screen.getByLabelText('New diagnosis keyword'), 'Test Old')
    await userEvent.click(screen.getByRole('button', { name: 'Add keyword' }))
    expect(await screen.findByText('This keyword exists but is no longer in use.')).toBeInTheDocument()
  })

  it('adds a free-text diagnosis row', async () => {
    const api = consultApi(DOCTOR, consult(), at('PUT', '/consultations/61', () => json(200, { id: 61, version: 4 })))
    await openConsultation()
    await userEvent.type(screen.getByLabelText('Free-text diagnosis'), 'Invented free diagnosis')
    await userEvent.click(screen.getByRole('button', { name: 'Add free text' }))
    expect(screen.getByRole('listitem', { name: 'Invented free diagnosis' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    await waitFor(() => expect(callsTo(api, 'PUT', '/consultations/61')).toHaveLength(1))
    expect((callsTo(api, 'PUT', '/consultations/61')[0]!.body as Record<string, any>).diagnoses).toEqual([{ diagnosis_keyword_id: null, text: 'Invented free diagnosis', journey_id: 301 }])
  })

  it('offers the three follow-up kinds, each with its own fields', async () => {
    const api = consultApi(DOCTOR, consult(), at('PUT', '/consultations/61', () => json(200, { id: 61, version: 4 })))
    await openConsultation()
    const kind = screen.getByLabelText('Follow-up')
    expect(within(kind).getAllByRole('option').map((o) => o.textContent)).toEqual(['Choose…', 'On a date', 'After an interval', 'Not required'])
    expect(screen.queryByLabelText('Follow-up date')).not.toBeInTheDocument()
    await userEvent.selectOptions(kind, 'On a date')
    await userEvent.type(screen.getByLabelText('Follow-up date'), '2027-01-10')
    expect(screen.queryByLabelText('Interval')).not.toBeInTheDocument()
    await userEvent.selectOptions(kind, 'Not required')
    expect(screen.queryByLabelText('Follow-up date')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    await waitFor(() => expect(callsTo(api, 'PUT', '/consultations/61')).toHaveLength(1))
    expect((callsTo(api, 'PUT', '/consultations/61')[0]!.body as Record<string, any>).follow_up).toEqual({ kind: 'not_required', due_on: null, interval_count: null, interval_unit: null, journey_id: null })
  })

  it('labels the controls and takes the keyboard (inv#13)', async () => {
    consultApi(DOCTOR)
    await openConsultation()
    for (const name of ['Weight (kg)', 'BP (mmHg)', 'Procedure', 'Search medicine', 'Follow-up', 'Allergies', 'Note for the desk (billing)', 'Prescription text']) {
      expect(screen.getByLabelText(name)).toBeInTheDocument()
    }
    screen.getByLabelText('Weight (kg)').focus()
    await userEvent.keyboard('60{Tab}')
    expect(screen.getByLabelText('BP (mmHg)')).toHaveFocus()
  })
})

describe('Doctor › Consultation: typed notes with versions (PRD #78 req. 11; AC-VOI-01)', () => {
  it('saves a note only on Save note, from the version it was based on, then marks it reviewed', async () => {
    const api = consultApi(
      DOCTOR, consult({ notes: { complaints: note(2, 'Invented earlier complaint') } }),
      at('POST', '/consultations/61/notes/complaints', () => json(201, { field: 'complaints', number: 3 })),
      at('POST', '/consultations/61/notes/complaints/review', () => json(200, { field: 'complaints', number: 2, reviewed: true })),
    )
    await openConsultation()
    const field = screen.getByRole('group', { name: 'Complaints note' })
    expect(within(field).getByRole('textbox', { name: 'Complaints' })).toHaveValue('Invented earlier complaint')
    expect(field).toHaveTextContent('Version 2')
    await userEvent.type(within(field).getByRole('textbox', { name: 'Complaints' }), ' and itching')
    // A draft that is not saved is never sent (AC-VOI-01).
    expect(callsTo(api, 'POST', '/consultations/61/notes/complaints')).toHaveLength(0)
    await userEvent.click(within(field).getByRole('button', { name: 'Save note' }))
    await waitFor(() => expect(callsTo(api, 'POST', '/consultations/61/notes/complaints')).toHaveLength(1))
    const call = callsTo(api, 'POST', '/consultations/61/notes/complaints')[0]!
    expect(call.body).toEqual({ text: 'Invented earlier complaint and itching', based_on: 2, reviewed: false })
    expect(call.headers['Idempotency-Key']).toBeTruthy()
    // The saved value stays the doctor's until saved: Mark reviewed marks the current version.
    await userEvent.click(await within(screen.getByRole('group', { name: 'Complaints note' })).findByRole('button', { name: 'Mark reviewed' }))
    await waitFor(() => expect(callsTo(api, 'POST', '/consultations/61/notes/complaints/review')).toHaveLength(1))
    expect(callsTo(api, 'POST', '/consultations/61/notes/complaints/review')[0]!.body).toEqual({ number: 3 })
  })

  it('discards a draft back to the saved value without a request', async () => {
    const api = consultApi(DOCTOR, consult({ notes: { findings: note(1, 'Invented finding') } }))
    await openConsultation()
    const field = screen.getByRole('group', { name: 'Clinical observations note' })
    await userEvent.type(within(field).getByRole('textbox', { name: 'Clinical observations' }), ' changed')
    await userEvent.click(within(field).getByRole('button', { name: 'Discard change' }))
    expect(within(field).getByRole('textbox', { name: 'Clinical observations' })).toHaveValue('Invented finding')
    expect(callsTo(api, 'POST', '/consultations/61/notes/findings')).toHaveLength(0)
  })

  it('shows the earlier versions of a note with who and when', async () => {
    consultApi(
      DOCTOR, consult({ notes: { treatment_advised: note(2, 'Invented advice two') } }),
      at('GET', '/consultations/61/notes/treatment_advised/versions', () =>
        json(200, {
          field: 'treatment_advised',
          versions: [
            { number: 2, text: 'Invented advice two', source: 'typed', saved_by: 5, saved_by_name: 'Test Doctor', saved_at: '2026-12-20T05:00:00Z', reviewed: false, reviewed_by: null, reviewed_by_name: null, reviewed_at: null },
            { number: 1, text: 'Invented advice one', source: 'typed', saved_by: 5, saved_by_name: 'Test Doctor', saved_at: '2026-12-20T04:50:00Z', reviewed: true, reviewed_by: 5, reviewed_by_name: 'Test Doctor', reviewed_at: '2026-12-20T04:55:00Z' },
          ],
        }),
      ),
    )
    await openConsultation()
    await userEvent.click(within(screen.getByRole('group', { name: 'Treatment advised note' })).getByRole('button', { name: '1 earlier version' }))
    const dialog = await screen.findByRole('dialog', { name: 'Treatment advised: versions' })
    expect(dialog).toHaveTextContent('Invented advice one')
    expect(dialog).toHaveTextContent('Version 1')
    expect(dialog).toHaveTextContent('Test Doctor')
  })

  it('shows the refusal of a stale note save on the note', async () => {
    consultApi(DOCTOR, consult({ notes: { complaints: note(1, 'Invented text') } }), at('POST', '/consultations/61/notes/complaints', () => failure(409, 'stale_record', 'This note was changed by someone else.', 'based_on')))
    await openConsultation()
    const field = screen.getByRole('group', { name: 'Complaints note' })
    await userEvent.type(within(field).getByRole('textbox', { name: 'Complaints' }), '!')
    await userEvent.click(within(field).getByRole('button', { name: 'Save note' }))
    expect(await within(screen.getByRole('group', { name: 'Complaints note' })).findByRole('alert')).toHaveTextContent('This note was changed by someone else.')
  })
})

describe('Doctor › Consultation: Submit (PRD #78 req. 10; BR-CON-018, AC-CON-02)', () => {
  it('saves the draft, then submits with the new version, and shows the consultation locked', async () => {
    let submitted = false
    const api = consultApi(
      DOCTOR, consult(),
      (url, init) => (url === '/api/v1/consultations/61' && (init.method ?? 'GET') === 'GET' && submitted ? json(200, SUBMITTED) : undefined),
      at('PUT', '/consultations/61', () => json(200, { id: 61, version: 4 })),
      at('POST', '/consultations/61/submit', () => {
        submitted = true
        return json(201, { id: 61, number: 1, status: 'submitted', version: 5 })
      }),
    )
    await openConsultation()
    await userEvent.click(screen.getByRole('button', { name: 'Submit consultation' }))
    await waitFor(() => expect(callsTo(api, 'POST', '/consultations/61/submit')).toHaveLength(1))
    expect(callsTo(api, 'PUT', '/consultations/61')).toHaveLength(1)
    expect(callsTo(api, 'POST', '/consultations/61/submit')[0]!.body).toEqual({ version: 4 })
    expect(callsTo(api, 'POST', '/consultations/61/submit')[0]!.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText('Submitted · version 1')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Submit consultation' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save draft' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Print case sheet' })).toBeInTheDocument()
  })

  it('does not submit when the save is refused', async () => {
    const api = consultApi(DOCTOR, consult(), at('PUT', '/consultations/61', () => failure(422, 'invalid_value', 'Choose an active clinical field.', 'vitals.0.clinical_field_id')))
    await openConsultation()
    await userEvent.click(screen.getByRole('button', { name: 'Submit consultation' }))
    expect(await screen.findByText('Choose an active clinical field.')).toBeInTheDocument()
    expect(callsTo(api, 'POST', '/consultations/61/submit')).toHaveLength(0)
  })

  it('shows a submit without a journey on the journey section (AC-CON-02)', async () => {
    consultApi(
      DOCTOR, consult({ consultation: { journeys: [] }, content: { journeys: [] } }),
      at('PUT', '/consultations/61', () => json(200, { id: 61, version: 4 })),
      at('POST', '/consultations/61/submit', () => failure(422, 'journey_required', 'Link at least one treatment journey before submitting.', 'journeys')),
    )
    await openConsultation()
    await userEvent.click(screen.getByRole('button', { name: 'Submit consultation' }))
    expect(await within(section('Journeys')).findByText('Link at least one treatment journey before submitting.')).toBeInTheDocument()
  })

  it('shows a submit without a follow-up decision on the follow-up', async () => {
    consultApi(
      DOCTOR, consult(),
      at('PUT', '/consultations/61', () => json(200, { id: 61, version: 4 })),
      at('POST', '/consultations/61/submit', () => failure(422, 'follow_up_required', 'Record the follow-up: a date, an interval or not required.', 'follow_up')),
    )
    await openConsultation()
    await userEvent.click(screen.getByRole('button', { name: 'Submit consultation' }))
    expect(await within(section('Follow-up and desk note')).findByText('Record the follow-up: a date, an interval or not required.')).toBeInTheDocument()
  })

  it('shows a missing required clinical field on that field', async () => {
    consultApi(
      DOCTOR, consult(),
      at('PUT', '/consultations/61', () => json(200, { id: 61, version: 4 })),
      at('POST', '/consultations/61/submit', () => failure(422, 'required', 'Weight is required before submitting.', 'vitals.5')),
    )
    await openConsultation()
    await userEvent.click(screen.getByRole('button', { name: 'Submit consultation' }))
    expect(await screen.findByText('Weight is required before submitting.')).toBeInTheDocument()
    expect(screen.getByLabelText('Weight (kg)')).toHaveAttribute('aria-invalid', 'true')
  })

  it('will not submit while a note change is unsaved', async () => {
    const api = consultApi(DOCTOR, consult({ notes: { complaints: note(1, 'Invented text') } }))
    await openConsultation()
    await userEvent.type(within(screen.getByRole('group', { name: 'Complaints note' })).getByRole('textbox', { name: 'Complaints' }), '!')
    await userEvent.click(screen.getByRole('button', { name: 'Submit consultation' }))
    expect(await screen.findByText('Save or discard the change to Complaints before submitting.')).toBeInTheDocument()
    expect(callsTo(api, 'PUT', '/consultations/61')).toHaveLength(0)
    expect(callsTo(api, 'POST', '/consultations/61/submit')).toHaveLength(0)
  })
})

describe('Doctor › Consultation: read-only, Reopen and versions (PRD #78 req. 10; BR-CON-018)', () => {
  it('shows a submitted consultation read-only with Print case sheet and Reopen', async () => {
    consultApi(DOCTOR, SUBMITTED)
    await openConsultation()
    expect(screen.getByText('Submitted · version 1')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save draft' })).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Complaints' })).not.toBeInTheDocument()
    const content = section('Consultation')
    expect(content).toHaveTextContent('Invented complaint text')
    expect(content).toHaveTextContent('Invented findings text')
    expect(content).toHaveTextContent('Weight')
    expect(content).toHaveTextContent('58.5')
    expect(content).toHaveTextContent('Test Acne')
    expect(content).toHaveTextContent('Invented free diagnosis')
    expect(content).toHaveTextContent('Test Peel')
    expect(content).toHaveTextContent('Invented patch test')
    expect(content).toHaveTextContent('Test Paracetamol')
    expect(content).toHaveTextContent('after food')
    expect(content).toHaveTextContent('Test CBC')
    expect(content).toHaveTextContent('10 Jan 2027')
    expect(content).toHaveTextContent('Invented desk note')
    expect(content).toHaveTextContent('Invented allergy')
    expect(screen.getByRole('button', { name: 'Reopen' })).toBeInTheDocument()
  })

  it('opens the case sheet from Print case sheet', async () => {
    consultApi(DOCTOR, SUBMITTED, on('GET', '/consultations/61/print', () => json(200, CASE_SHEET)))
    await openConsultation()
    await userEvent.click(screen.getByRole('button', { name: 'Print case sheet' }))
    expect(await screen.findByRole('article', { name: 'Case sheet' })).toBeInTheDocument()
  })

  it('does not offer Reopen when the server does not allow it', async () => {
    consultApi(DOCTOR, consult({ ...SUBMITTED, consultation: { ...SUBMITTED.consultation, can: { edit: false, reopen: false, start_journey: false, print: true } } }))
    await openConsultation()
    expect(screen.queryByRole('button', { name: 'Reopen' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Print case sheet' })).toBeInTheDocument()
  })

  it('needs a reason to reopen, then posts it with the version and shows the draft again', async () => {
    let reopened = false
    const api = consultApi(
      DOCTOR, SUBMITTED,
      (url, init) =>
        url === '/api/v1/consultations/61' && (init.method ?? 'GET') === 'GET' && reopened
          ? json(200, consult({ consultation: { status: 'reopened', submitted_version: 1, version: 6 }, content: FULL_CONTENT, versions: [submittedVersions[1]] }))
          : undefined,
      at('POST', '/consultations/61/reopen', () => {
        reopened = true
        return json(200, { id: 61, status: 'reopened', version: 6 })
      }),
    )
    await openConsultation()
    await userEvent.click(screen.getByRole('button', { name: 'Reopen' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reopen consultation' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen consultation' }))
    expect(within(dialog).getByText('Enter the reason for reopening.')).toBeInTheDocument()
    expect(callsTo(api, 'POST', '/consultations/61/reopen')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Invented reason to add a medicine')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen consultation' }))
    await waitFor(() => expect(callsTo(api, 'POST', '/consultations/61/reopen')).toHaveLength(1))
    const call = callsTo(api, 'POST', '/consultations/61/reopen')[0]!
    expect(call.body).toEqual({ version: 5, reason: 'Invented reason to add a medicine' })
    expect(call.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByRole('button', { name: 'Submit consultation' })).toBeInTheDocument()
    expect(screen.getByText('Reopened')).toBeInTheDocument()
  })

  it('shows a refused reopen in the dialog', async () => {
    consultApi(DOCTOR, SUBMITTED, at('POST', '/consultations/61/reopen', () => failure(403, 'amend_not_allowed', 'You may not reopen this consultation.')))
    await openConsultation()
    await userEvent.click(screen.getByRole('button', { name: 'Reopen' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reopen consultation' })
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Invented reason')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen consultation' }))
    expect(await within(dialog).findByText('You may not reopen this consultation.')).toBeInTheDocument()
  })

  it('lists the versions with who, when and why, and opens an earlier one', async () => {
    const api = consultApi(
      DOCTOR,
      consult({
        consultation: { status: 'submitted', submitted_version: 2, version: 7, can: { edit: false, reopen: true, start_journey: false, print: true } },
        shown: { source: 'live', number: null },
        content: FULL_CONTENT,
        versions: submittedVersions,
      }),
      at('GET', '/consultations/61/versions/1', () =>
        json(200, {
          consultation_id: 61, ...submittedVersions[1],
          content: { ...FULL_CONTENT, billing_comment: 'Invented first desk note', procedures: [], prescription: null },
          notes: {},
        }),
      ),
    )
    await openConsultation()
    const versions = screen.getByRole('list', { name: 'Versions' })
    const buttons = within(versions).getAllByRole('button')
    expect(buttons).toHaveLength(2)
    expect(buttons[0]).toHaveTextContent('Version 2')
    expect(buttons[0]).toHaveTextContent('Test Doctor')
    expect(buttons[0]).toHaveTextContent('Invented reason to add a medicine')
    expect(buttons[0]).toHaveAttribute('aria-current', 'true')
    expect(buttons[1]).toHaveTextContent('Version 1')
    await userEvent.click(buttons[1]!)
    await waitFor(() => expect(callsTo(api, 'GET', '/consultations/61/versions/1')).toHaveLength(1))
    expect(await within(section('Consultation')).findByText('Invented first desk note')).toBeInTheDocument()
    expect(section('Consultation')).toHaveTextContent('Version 1')
  })

  it('does not open a version chosen before Reopen once the screen becomes the form (F-09-V R3)', async () => {
    let reopened = false
    consultApi(
      DOCTOR,
      consult({
        consultation: { status: 'submitted', submitted_version: 2, version: 7, can: { edit: false, reopen: true, start_journey: false, print: true } },
        shown: { source: 'live', number: null },
        content: FULL_CONTENT,
        versions: submittedVersions,
      }),
      (url, init) =>
        url === '/api/v1/consultations/61' && (init.method ?? 'GET') === 'GET' && reopened
          ? json(200, consult({ consultation: { status: 'reopened', submitted_version: 2, version: 8 }, content: FULL_CONTENT, versions: submittedVersions }))
          : undefined,
      at('GET', '/consultations/61/versions/1', () => json(200, { consultation_id: 61, ...submittedVersions[1], content: FULL_CONTENT, notes: {} })),
      at('POST', '/consultations/61/reopen', () => {
        reopened = true
        return json(200, { id: 61, status: 'reopened', version: 8 })
      }),
    )
    await openConsultation()
    await userEvent.click(within(screen.getByRole('list', { name: 'Versions' })).getAllByRole('button')[1]!)
    expect(await within(section('Consultation')).findByText(/Version 1/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Reopen' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reopen consultation' })
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Invented reason')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen consultation' }))
    expect(await screen.findByRole('button', { name: 'Submit consultation' })).toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: 'Version 1' })).not.toBeInTheDocument()
  })

  it('shows a reader the last submitted version, with the journeys of that version and no editing', async () => {
    consultApi(
      DOCTOR,
      consult({
        consultation: { status: 'reopened', submitted_version: 1, version: 8, journeys: [ACNE, HAIR], can: { edit: false, reopen: false, start_journey: false, print: true }, linkable_journeys: [] },
        shown: { source: 'version', number: 1 },
        content: { ...FULL_CONTENT, journeys: [ACNE] },
        versions: [submittedVersions[1]],
      }),
    )
    await openConsultation()
    const journeys = section('Journeys')
    expect(journeys).toHaveTextContent('Test Acne Peel')
    expect(journeys).not.toHaveTextContent('Test Hair Therapy')
    expect(section('Consultation')).toHaveTextContent('Version 1')
    expect(screen.queryByRole('button', { name: 'Save draft' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Unlink Test Acne Peel' })).not.toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------------------------------------------------
// The case sheet

const CASE_SHEET = {
  consultation_id: 61, number: 2,
  header: { branch_id: 11, name: 'Test Clinic', logo_file_id: null, header_lines: ['Skin and hair care'], address: '5 Test Road, Test City', phone: '+910000000000', email: null, gstin: null, drug_licence_numbers: null },
  paper_size: 'A4', consulted_on: '2026-12-20',
  patient: { id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', age: 36, gender: 'Female', mobile: '+919000000001', address: '1 Test Lane' },
  doctor: { name: 'Dr. Test Doctor', registration_number: 'TST-1234' },
  clinical: {
    complaints: 'Invented complaint text', findings: 'Invented findings text', treatment_advised: 'Invented advice text',
    vitals: FULL_CONTENT.vitals, diagnoses: FULL_CONTENT.diagnoses, procedures: FULL_CONTENT.procedures, investigations: FULL_CONTENT.investigations,
    follow_up: FULL_CONTENT.follow_up,
  },
  medicines: [{ medicine: 'Test Paracetamol', unit: 'Test Tablet', dosage: '1 tab', days: 5, remarks: 'after food' }],
  prescription_text: 'Invented prescription text',
  journeys: ['Test Acne Peel', 'Test Hair Therapy'],
  allergies: 'Invented allergy', footer: { consultant: 'Dr. Test Doctor' },
}

describe('Case sheet print page (PRD #78 req. 12; REQ-PRT-001, §10.1.6)', () => {
  it('shows the blocks of the A4 case sheet and prints through the browser', async () => {
    fakeFetch(signedIn(DOCTOR), on('GET', '/consultations/61/print', () => json(200, CASE_SHEET)))
    renderApp('/doctor/consultations/61/print')
    const sheet = await screen.findByRole('article', { name: 'Case sheet' })
    expect(sheet).toHaveAttribute('data-paper', 'A4')
    // The case sheet prints the 'Page x of y' counter (F-09-V R2).
    expect(sheet).toHaveAttribute('data-page-numbers')
    // The header from the organisation and branch.
    expect(sheet).toHaveTextContent('Test Clinic')
    expect(sheet).toHaveTextContent('Skin and hair care')
    expect(sheet).toHaveTextContent('5 Test Road, Test City')
    // The patient block.
    const patient = within(sheet).getByRole('region', { name: 'Patient' })
    expect(patient).toHaveTextContent('Test Patient One')
    expect(patient).toHaveTextContent('36 years · Female')
    expect(patient).toHaveTextContent('+919000000001')
    expect(patient).toHaveTextContent('1 Test Lane')
    expect(patient).toHaveTextContent('RA-000101')
    expect(patient).toHaveTextContent('20 Dec 2026')
    expect(patient).toHaveTextContent('Dr. Test Doctor')
    // The clinical block.
    const clinical = within(sheet).getByRole('region', { name: 'Clinical' })
    expect(clinical).toHaveTextContent('Invented findings text')
    expect(clinical).toHaveTextContent('Invented advice text')
    expect(clinical).toHaveTextContent('Test Peel')
    expect(clinical).toHaveTextContent('Test CBC')
    expect(clinical).toHaveTextContent('10 Jan 2027')
    expect(clinical).toHaveTextContent('Test Acne')
    // The medicines table.
    const table = within(sheet).getByRole('table', { name: 'Medicines' })
    for (const header of ['Item', 'Unit', 'Dosage', 'Days', 'Remarks']) expect(within(table).getByRole('columnheader', { name: header })).toBeInTheDocument()
    expect(table).toHaveTextContent('Test Paracetamol')
    expect(table).toHaveTextContent('after food')
    expect(sheet).toHaveTextContent('Invented prescription text')
    // The added fields and the footer.
    expect(sheet).toHaveTextContent('Test Acne Peel, Test Hair Therapy')
    expect(sheet).toHaveTextContent('TST-1234')
    expect(sheet).toHaveTextContent('Invented allergy')
    expect(within(sheet).getByRole('contentinfo')).toHaveTextContent('Consultant signature')
    expect(within(sheet).getByRole('contentinfo')).toHaveTextContent('Dr. Test Doctor')
    await userEvent.click(screen.getByRole('button', { name: 'Print' }))
    expect(window.print).toHaveBeenCalledTimes(1)
  })

  it('leaves out allergies when none are recorded and asks for the version in the address', async () => {
    const api = fakeFetch(signedIn(DOCTOR), at('GET', '/consultations/61/print', () => json(200, { ...CASE_SHEET, allergies: null, number: 1 })))
    renderApp('/doctor/consultations/61/print?version=1')
    const sheet = await screen.findByRole('article', { name: 'Case sheet' })
    expect(sheet).not.toHaveTextContent('Allergies')
    expect(api.mock.calls.some(([u]) => String(u) === '/api/v1/consultations/61/print?version=1')).toBe(true)
  })

  it('shows loading and the refusal of a draft', async () => {
    fakeFetch(signedIn(DOCTOR), on('GET', '/consultations/61/print', () => never()))
    renderApp('/doctor/consultations/61/print')
    expect(await screen.findByText('Loading the case sheet…')).toBeInTheDocument()
    vi.unstubAllGlobals()
    fakeFetch(signedIn(DOCTOR), on('GET', '/consultations/61/print', () => failure(409, 'consultation_not_submitted', 'This consultation has not been submitted yet.')))
    renderApp('/doctor/consultations/61/print')
    expect(await screen.findByText('This consultation has not been submitted yet.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Print' })).not.toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------------------------------------------------
// The journey view (AC-CON-03)

const JOURNEY_DETAIL = {
  journey: JOURNEY, patient: { id: 101, name: 'Test Patient One', number: 'RA-000101' }, scheduled: [],
  actions: { edit: false, hold: false, resume: false, complete: false, discontinue: false, reopen: false, add_note: false, record_session: false, undo_session: false, complete_session: false },
}
const JOURNEY_CONSULTATIONS = {
  journey_id: 301,
  items: [
    {
      id: 61, consulted_on: '2026-12-20', doctor_id: 21, doctor: 'Dr. Test Doctor', status: 'submitted', number: 2, submitted_at: '2026-12-20T07:00:00Z',
      diagnoses: [{ id: 7, diagnosis_keyword_id: 71, keyword: 'Test Acne', text: null, journey_id: 301 }],
      procedures: [{ id: 11, procedure: 'Test Peel', journey_id: 301, instructions: 'Invented patch test', planned_sessions: 3 }],
      prescription_lines: [{ id: 31, medicine: 'Test Paracetamol', dosage: '1 tab', days: 5, journey_id: 301 }],
      investigations: [], follow_up: { id: 51, kind: 'date', due_on: '2027-01-10', journey_id: 301 },
    },
  ],
}
const TIMELINE = {
  items: [
    { source: 'consultation', event_id: 9, kind: 'consultation_amended', label: 'Consultation amended · version 2', at: '2026-12-20T07:00:00Z', user: 'Test Doctor', fields: null, appointment: null, consultation_id: 61, consultation: { number: 2, doctor: 'Dr. Test Doctor' } },
  ],
  page: 1, page_size: 20, total: 1, has_more: false,
}
function journeyApi(permissions: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/journeys/301', () => json(200, JOURNEY_DETAIL)),
    on('GET', '/journeys/options', () => json(200, JOURNEY_OPTIONS)),
    at('GET', '/journeys/301/timeline', () => json(200, TIMELINE)),
  )
}

describe('Journey view: Consultations (PRD #78 req. 5; AC-CON-03)', () => {
  it('lists the journey’s consultations with only their own items, and links the timeline item', async () => {
    journeyApi(['journeys.view', VIEW], on('GET', '/journeys/301/consultations', () => json(200, JOURNEY_CONSULTATIONS)))
    renderApp('/reception/treatments/301')
    const card = await screen.findByRole('region', { name: 'Consultations' })
    expect(await within(card).findByText('20 Dec 2026')).toBeInTheDocument()
    expect(card).toHaveTextContent('Dr. Test Doctor')
    expect(card).toHaveTextContent('Test Acne')
    expect(card).toHaveTextContent('Test Peel')
    expect(card).toHaveTextContent('Test Paracetamol')
    expect(card).toHaveTextContent('10 Jan 2027')
    expect(within(card).getByRole('link', { name: 'Open consultation of 20 Dec 2026' })).toHaveAttribute('href', '/doctor/consultations/61')
    const timeline = await screen.findByRole('list', { name: 'Timeline' })
    expect(within(timeline).getByRole('link', { name: 'Consultation amended · version 2' })).toHaveAttribute('href', '/doctor/consultations/61')
  })

  it('shows loading, empty and error states of the section', async () => {
    journeyApi(['journeys.view', VIEW], on('GET', '/journeys/301/consultations', () => never()))
    renderApp('/reception/treatments/301')
    expect(await screen.findByText('Loading the consultations…')).toBeInTheDocument()
    vi.unstubAllGlobals()
    journeyApi(['journeys.view', VIEW], on('GET', '/journeys/301/consultations', () => json(200, { journey_id: 301, items: [] })))
    renderApp('/reception/treatments/301')
    expect(await screen.findByText('No consultations yet')).toBeInTheDocument()
    vi.unstubAllGlobals()
    journeyApi(['journeys.view', VIEW], on('GET', '/journeys/301/consultations', () => failure(500, 'server_error', 'The server had a problem.')))
    renderApp('/reception/treatments/301')
    expect(await screen.findByText('The consultations could not be loaded')).toBeInTheDocument()
  })

  it('is not shown, and not asked for, without consultations.view', async () => {
    const api = journeyApi(['journeys.view'])
    renderApp('/reception/treatments/301')
    expect(await screen.findByRole('heading', { name: 'Test Acne Peel' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Consultations' })).not.toBeInTheDocument()
    expect(api.mock.calls.some(([u]) => String(u).includes('/consultations'))).toBe(false)
  })
})
