import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-06-T4 (Master PRD F-06-T05; PRD #44 req. 1, 2, 7 to 11): Reception › Register / search,
// Reception › Patients, the New visit, edit and close dialogs and the OP slip. Invented data only.

const VIEW = 'patients.view'
const MANAGE = 'patients.manage'
const CLOSE = 'patients.close_duplicate'

const OPTIONS = {
  genders: [
    { id: 1, name: 'Female', system_code: null },
    { id: 2, name: 'Male', system_code: null },
  ],
  enquiry_sources: [{ id: 5, name: 'Walk-in', system_code: null }],
  referral_agents: [{ id: 6, name: 'Sample agent', system_code: null }],
  countries: [{ id: 1, name: 'India', system_code: null }],
  appointment_types: [
    { id: 7, name: 'Consultation', system_code: 'consultation' },
    { id: 8, name: 'Follow-up', system_code: null },
  ],
  doctors: [
    { id: 21, name: 'Dr. Test Doctor', department_id: 31 },
    { id: 22, name: 'Dr. Other Doctor', department_id: null },
  ],
  departments: [
    { id: 31, name: 'Test Department' },
    { id: 32, name: 'Second Department' },
  ],
  page_size: 20,
  close_duplicates: true,
}

const row = (over: Record<string, unknown>) => ({
  id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', age: 36, dob_is_estimated: false,
  gender: 'Female', mobile: '+919000000001', branch_id: 11, registered_at: '2026-11-01T04:00:00Z',
  last_visit: { visited_at: '2026-12-01T05:00:00Z', doctor: 'Dr. Test Doctor' }, closed_into: null, ...over,
})
const ONE = row({})
const TWO = row({ id: 102, patient_number: 'RA-000102', full_name: 'Test Patient Two', age: 29, mobile: '+919000000002', last_visit: null })
const KEPT = { id: 102, patient_number: 'RA-000102', full_name: 'Test Patient Two' }

const DETAILS = {
  id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', mobile: '+919000000001',
  alternate_phone: '+919000000009', date_of_birth: '1990-05-01', dob_is_estimated: false, age: 36, gender_id: 1,
  gender: 'Female', email: null, address: '1 Test Lane', country_id: 1, country: 'India', notes: 'Prefers morning visits',
  enquiry_source_id: 5, enquiry_source: 'Walk-in', referral_agent_id: null, referral_agent: null, referred_by: null,
  first_visit_date: '2026-11-01', registered_at: '2026-11-01T04:00:00Z', branch_id: 11, is_active: true, version: 3,
  opening_balance: '250.00', closed_into: null, closed_at: null, closed_by: null, closed_reason: null, closed_records: [],
  documents: [{ id: 9, title: 'Sample report', document_type_id: 1, document_type: 'Lab report', document_date: '2026-11-02', notes: null }],
}
const CLOSED = { ...DETAILS, closed_at: '2026-12-17T05:00:00Z', closed_by: 1, closed_reason: 'Registered twice', closed_into: KEPT }
const VISITS = {
  items: [
    {
      id: 501, visit_number: 'OP000012', visited_at: '2026-12-01T05:00:00Z', doctor_id: 21, doctor: 'Dr. Test Doctor',
      branch_id: 11, branch: 'Test Branch One', department_id: 31, department: 'Test Department', appointment_type_id: 7,
      visit_type: 'Consultation', consultation_fee_due: '500.00', registration_fee_due: '0.00',
    },
  ],
  total: 1, page: 1, page_size: 20,
}
const SLIP = {
  header: {
    branch_id: 11, name: 'Test Clinic', logo_file_id: null, header_lines: ['Sample header line'], address: '1 Test Road',
    phone: '0471000000', email: null, gstin: null, drug_licence_numbers: null,
  },
  paper_size: 'A5', visit_id: 502, patient_id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One',
  age: 36, gender: 'Female', mobile: '+919000000001', visit_number: 'OP000013', visited_at: '2026-12-17T05:00:00Z',
  visit_date: '2026-12-17', visit_time: '10:30', doctor: 'Dr. Test Doctor', department: 'Test Department', visit_type: 'Consultation',
  registration_fee_due: '200.00', registration_fee_note: null, consultation_fee_due: '500.00', consultation_fee_note: null,
}
const CHARGES = {
  doctor_id: 21, patient_id: null, consultation_fee_due: '500.00', consultation_fee_note: null,
  registration_fee_due: '200.00', registration_fee_note: null,
}
const page = (items: unknown[], total = items.length) => ({ items, total, page: 1, page_size: 20 })
const failure = (status: number, code: string, message: string, field: string | null = null, details?: unknown) =>
  json(status, { error: { code, message, field, request_id: 'r1', ...(details ? { details } : {}) } })
const bodyOf = (init: RequestInit) => JSON.parse(String(init.body)) as Record<string, unknown>

const signedIn = (permissions: string[]): Route => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))

/** An answer that never arrives, to see the loading state. */
const never = (): Response => new Promise<Response>(() => {}) as unknown as Response

function receptionApi(permissions: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/reception/options', () => json(200, OPTIONS)),
    on('POST', '/patients/search', () => json(200, page([ONE, TWO]))),
    on('POST', '/patients/duplicates', () => json(200, { items: [] })),
    on('GET', '/patients/101', () => json(200, DETAILS)),
    on('GET', '/patients/101/visits?page=1', () => json(200, VISITS)),
    on('POST', '/visits/charges', () => json(200, CHARGES)),
  )
}

const FULL = [VIEW, MANAGE]
const ADMIN = [VIEW, MANAGE, CLOSE]

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

const searchBox = () => screen.findByRole('searchbox', { name: /Name, mobile or patient ID/ })
const results = () => screen.findByRole('table', { name: 'Search results' })
const newPatientForm = () => screen.findByRole('form', { name: 'New patient' })

describe('menu and permissions', () => {
  it('shows Register / search and Patients to a user with patients.view', async () => {
    receptionApi([VIEW])
    renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByRole('link', { name: 'Register / search' })).toHaveAttribute('href', '/reception/register')
    expect(within(nav).getByRole('link', { name: 'Patients' })).toHaveAttribute('href', '/reception/patients')
  })

  it('leaves the entries and the screens out without patients.view', async () => {
    fakeFetch(signedIn(['audit.view']))
    renderApp('/reception/register')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).queryByRole('link', { name: 'Register / search' })).not.toBeInTheDocument()
    expect(within(nav).queryByRole('link', { name: 'Patients' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Register or find a patient' })).not.toBeInTheDocument()
    expect(screen.getByText('This page does not exist')).toBeInTheDocument()
  })

  it('a viewer sees the search and the details but no write action', async () => {
    receptionApi([VIEW])
    renderApp('/reception/register')
    const table = await results()
    expect(within(table).getByText('Test Patient One')).toBeInTheDocument()
    expect(within(table).queryByRole('button', { name: /New visit/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'New patient' })).not.toBeInTheDocument()
    await userEvent.click(within(table).getByRole('button', { name: 'Details of Test Patient One' }))
    expect(await screen.findByRole('table', { name: 'Past visits' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Edit details' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'New visit' })).not.toBeInTheDocument()
  })
})

describe('Register / search: search first', () => {
  it('shows a loading state while the patients load', async () => {
    receptionApi(FULL, on('POST', '/patients/search', () => never()))
    renderApp('/reception/register')
    expect(await screen.findByText('Loading patients…')).toBeInTheDocument()
  })

  it('shows the recent patients with number, age, gender, mobile and last visit', async () => {
    receptionApi(FULL)
    renderApp('/reception/register')
    const table = await results()
    const first = within(table).getByText('Test Patient One').closest('tr') as HTMLElement
    expect(first).toHaveTextContent('RA-000101')
    expect(first).toHaveTextContent('+919000000001')
    expect(first).toHaveTextContent(/36/)
    expect(first).toHaveTextContent('Female')
    expect(first).toHaveTextContent('Dr. Test Doctor')
    const second = within(table).getByText('Test Patient Two').closest('tr') as HTMLElement
    expect(second).toHaveTextContent('No visit yet')
  })

  it('searches by what is typed, in the request body and never in the address', async () => {
    const f = receptionApi(FULL)
    renderApp('/reception/register')
    await results()
    await userEvent.type(await searchBox(), 'Asha')
    await waitFor(() => expect(callsTo(f, 'POST', '/patients/search').some((c) => c.body.q === 'Asha')).toBe(true))
    expect(callsTo(f, 'POST', '/patients/search').at(-1)!.body).toEqual({ q: 'Asha', filter: 'all', page: 1 })
    expect(f.mock.calls.every(([u]) => !String(u).includes('Asha'))).toBe(true)
  })

  it('says so when nothing matches', async () => {
    receptionApi(FULL, on('POST', '/patients/search', () => json(200, page([]))))
    renderApp('/reception/register')
    expect(await screen.findByText('No match')).toBeInTheDocument()
    expect(screen.getByText(/Register them on the right/)).toBeInTheDocument()
  })

  it('shows the error with a way to try again', async () => {
    let fail = true
    receptionApi(
      FULL,
      on('POST', '/patients/search', () =>
        fail ? failure(500, 'server_error', 'The server had a problem.') : json(200, page([ONE])),
      ),
    )
    renderApp('/reception/register')
    expect(await screen.findByText('The server had a problem.')).toBeInTheDocument()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Test Patient One')).toBeInTheDocument()
  })

  it('shows the details and past visits of a result: opening balance and documents too', async () => {
    receptionApi(FULL)
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    const panel = await screen.findByRole('region', { name: 'Patient details' })
    expect(await within(panel).findByText('1 Test Lane')).toBeInTheDocument()
    expect(within(panel).getByText('Prefers morning visits')).toBeInTheDocument()
    expect(within(panel).getByText(/250\.00/)).toBeInTheDocument()
    const visits = await within(panel).findByRole('table', { name: 'Past visits' })
    expect(visits).toHaveTextContent('OP000012')
    expect(visits).toHaveTextContent('Dr. Test Doctor')
    expect(visits).toHaveTextContent('Test Branch One')
    expect(visits).toHaveTextContent('Consultation')
    expect(within(panel).getByText('Sample report')).toBeInTheDocument()
  })

  // A window opened after an awaited request is blocked as a pop-up, so the window opens at the
  // click and is sent to the signed link when it arrives (Verify R9; review #48 F5).
  function blankWindow() {
    const win = { location: { href: '' }, opener: {} as unknown, close: vi.fn() }
    const open = vi.fn(() => win)
    vi.stubGlobal('open', open)
    return { win, open }
  }

  it('opens a document through its signed link, in a window opened at the click', async () => {
    const { win, open } = blankWindow()
    let release!: (r: Response) => void
    const link = new Promise<Response>((resolve) => {
      release = resolve
    })
    receptionApi(FULL, on('GET', '/patients/101/documents/9/link', () => link as unknown as Response))
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Open Sample report' }))
    // Opened before the link arrives, and cut off from this page.
    expect(open).toHaveBeenCalledTimes(1)
    expect(open).toHaveBeenCalledWith('', '_blank')
    expect(win.opener).toBeNull()
    release(json(200, { url: '/api/v1/files/signed-sample', expires_in: 60 }))
    await waitFor(() => expect(win.location.href).toBe('/api/v1/files/signed-sample'))
    expect(open).toHaveBeenCalledTimes(1)
    expect(win.close).not.toHaveBeenCalled()
  })

  it('closes the window it opened when the link cannot be had', async () => {
    const { win } = blankWindow()
    receptionApi(FULL, on('GET', '/patients/101/documents/9/link', () => failure(404, 'not_found', 'Record not found.')))
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Open Sample report' }))
    expect(await screen.findByText('Record not found.')).toBeInTheDocument()
    expect(win.close).toHaveBeenCalledTimes(1)
    expect(win.location.href).toBe('')
  })

  it('marks a visit that came from a follow-up', async () => {
    receptionApi(FULL, on('GET', '/patients/101/visits?page=1', () => json(200, { ...VISITS, items: VISITS.items.map((v) => ({ ...v, follow_up_id: 12 })) })))
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    const panel = await screen.findByRole('region', { name: 'Patient details' })
    const visits = await within(panel).findByRole('table', { name: 'Past visits' })
    expect(within(visits).getByText('Follow-up')).toBeInTheDocument()
  })

  it('shows an error state for the past visits', async () => {
    receptionApi(FULL, on('GET', '/patients/101/visits?page=1', () => failure(500, 'server_error', 'Visits could not be read.')))
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    expect(await screen.findByText('Visits could not be read.')).toBeInTheDocument()
  })

  it('shows an empty state when there are no past visits', async () => {
    receptionApi(FULL, on('GET', '/patients/101/visits?page=1', () => json(200, page([]))))
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    expect(await screen.findByText('No visits yet')).toBeInTheDocument()
  })
})

describe('Register: the new patient form', () => {
  async function fillRequired(name = 'Test Patient Three', mobile = '9000000003') {
    await userEvent.type(screen.getByLabelText(/^Full name/), name)
    await userEvent.type(screen.getByLabelText(/^Mobile/), mobile)
    await userEvent.type(screen.getByLabelText(/Age \(years\)/), '41')
    await userEvent.selectOptions(screen.getByLabelText(/^Gender/), 'Female')
    await userEvent.selectOptions(screen.getByLabelText(/^Doctor/), 'Dr. Test Doctor')
  }
  const save = () => userEvent.click(screen.getByRole('button', { name: 'Save and open visit' }))

  it('names the missing field the server reports and saves nothing', async () => {
    const f = receptionApi(FULL, on('POST', '/patients', () => failure(422, 'required', 'Gender is required.', 'gender_id')))
    renderApp('/reception/register')
    const form = await newPatientForm()
    await save()
    const gender = within(form).getByLabelText(/^Gender/)
    expect(await within(form).findByText('Gender is required.')).toBeInTheDocument()
    expect(gender).toHaveAttribute('aria-invalid', 'true')
    expect(gender).toHaveAccessibleDescription(/Gender is required\./)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(callsTo(f, 'POST', '/patients')).toHaveLength(1)
  })

  it('names a missing doctor under the doctor field', async () => {
    receptionApi(FULL, on('POST', '/patients', () => failure(422, 'required', 'Doctor is required.', 'visit.doctor_id')))
    renderApp('/reception/register')
    const form = await newPatientForm()
    await save()
    expect(await within(form).findByText('Doctor is required.')).toBeInTheDocument()
    expect(within(form).getByLabelText(/^Doctor/)).toHaveAttribute('aria-invalid', 'true')
  })

  it('shows the charges from the server when a doctor is chosen, including a waived fee', async () => {
    const f = receptionApi(
      FULL,
      on('POST', '/visits/charges', () => json(200, { ...CHARGES, registration_fee_due: '0.00', registration_fee_note: 'registration_valid' })),
    )
    renderApp('/reception/register')
    const form = await newPatientForm()
    await userEvent.selectOptions(within(form).getByLabelText(/^Doctor/), 'Dr. Test Doctor')
    const charges = await within(form).findByRole('group', { name: 'Charges due' })
    await waitFor(() => expect(charges).toHaveTextContent(/500\.00/))
    expect(charges).toHaveTextContent(/Registration fee/)
    expect(charges).toHaveTextContent(/registration is still valid/i)
    expect(callsTo(f, 'POST', '/visits/charges')[0]!.body).toEqual({ doctor_id: 21 })
  })

  it('takes the department of the doctor and the consultation visit type by default', async () => {
    receptionApi(FULL)
    renderApp('/reception/register')
    const form = await newPatientForm()
    await userEvent.selectOptions(within(form).getByLabelText(/^Doctor/), 'Dr. Test Doctor')
    expect(within(form).getByLabelText(/^Department/)).toHaveValue('31')
    expect(within(form).getByLabelText(/^Visit type/)).toHaveValue('7')
  })

  it('registers the patient, opens the visit and shows the OP slip; the form is cleared', async () => {
    const f = receptionApi(
      FULL,
      on('POST', '/patients', () => json(201, { patient: DETAILS, visit: { id: 502, visit_number: 'OP000013' }, slip: SLIP })),
    )
    renderApp('/reception/register')
    await newPatientForm()
    await fillRequired()
    await save()
    const slip = await screen.findByRole('dialog', { name: 'OP slip' })
    expect(slip).toHaveTextContent('OP000013')
    // The A5 OP slip prints no 'Page x of y' counter; only the case sheet does (F-09-V R2).
    expect(within(slip).getByRole('article', { name: 'OP slip' })).not.toHaveAttribute('data-page-numbers')
    expect(slip).toHaveTextContent('RA-000101')
    const [call] = callsTo(f, 'POST', '/patients')
    expect(call!.body).toMatchObject({
      full_name: 'Test Patient Three', mobile: '9000000003', age: 41, gender_id: 1,
      visit: { doctor_id: 21, department_id: 31, appointment_type_id: 7 },
    })
    expect(call!.body.confirm_new).toBeFalsy()
    expect(call!.headers['Idempotency-Key']).toMatch(/\S{8,}/)
    await userEvent.click(within(slip).getByRole('button', { name: 'Done' }))
    expect(screen.getByLabelText(/^Full name/)).toHaveValue('')
    expect(await screen.findByText(/Patient RA-000101 saved and visit OP000013 opened/)).toBeInTheDocument()
  })

  it('a second click after a failure sends the same request id', async () => {
    let calls = 0
    const f = receptionApi(
      FULL,
      on('POST', '/patients', () => {
        calls += 1
        return calls === 1 ? failure(500, 'server_error', 'The server had a problem.') : json(201, { patient: DETAILS, visit: { id: 502 }, slip: SLIP })
      }),
    )
    renderApp('/reception/register')
    await newPatientForm()
    await fillRequired()
    await save()
    expect(await screen.findByText('The server had a problem.')).toBeInTheDocument()
    await save()
    await screen.findByRole('dialog', { name: 'OP slip' })
    const keys = callsTo(f, 'POST', '/patients').map((c) => c.headers['Idempotency-Key'])
    expect(keys).toHaveLength(2)
    expect(keys[0]).toBe(keys[1])
  })

  it('lists the possible duplicates a refused save returns; a new visit for them opens the New visit dialog', async () => {
    const f = receptionApi(
      FULL,
      on('POST', '/patients', () =>
        failure(409, 'possible_duplicates', 'Possible duplicates of this patient were found.', null, {
          items: [{ ...ONE, reasons: ['same_mobile'] }, { ...TWO, reasons: ['similar_name_same_dob'] }],
        }),
      ),
    )
    renderApp('/reception/register')
    await newPatientForm()
    await fillRequired('Test Patient One', '9000000001')
    await save()
    const list = await screen.findByRole('group', { name: 'Possible duplicates' })
    expect(list).toHaveTextContent('Test Patient One')
    expect(list).toHaveTextContent('RA-000101')
    expect(list).toHaveTextContent(/Same mobile/)
    expect(list).toHaveTextContent(/Similar name and date of birth/)
    expect(callsTo(f, 'POST', '/patients')[0]!.body.confirm_new).toBeFalsy()
    await userEvent.click(within(list).getByRole('button', { name: 'New visit for Test Patient One' }))
    expect(await screen.findByRole('dialog', { name: 'New visit · Test Patient One' })).toBeInTheDocument()
  })

  it('"Different person: save as new" sends confirm_new with a new request id', async () => {
    let calls = 0
    const f = receptionApi(
      FULL,
      on('POST', '/patients', () => {
        calls += 1
        return calls === 1
          ? failure(409, 'possible_duplicates', 'Possible duplicates.', null, { items: [{ ...ONE, reasons: ['same_mobile'] }] })
          : json(201, { patient: DETAILS, visit: { id: 502 }, slip: SLIP })
      }),
    )
    renderApp('/reception/register')
    await newPatientForm()
    await fillRequired('Test Patient One', '9000000001')
    await save()
    await userEvent.click(await screen.findByRole('button', { name: 'Different person: save as new' }))
    await screen.findByRole('dialog', { name: 'OP slip' })
    const [first, second] = callsTo(f, 'POST', '/patients')
    expect(second!.body.confirm_new).toBe(true)
    expect(second!.headers['Idempotency-Key']).not.toBe(first!.headers['Idempotency-Key'])
  })

  it('checks the mobile against existing patients while typing and shows who has it', async () => {
    const f = receptionApi(FULL, on('POST', '/patients/duplicates', () => json(200, { items: [{ ...ONE, reasons: ['same_mobile'] }] })))
    renderApp('/reception/register')
    await newPatientForm()
    await userEvent.type(screen.getByLabelText(/^Mobile/), '9000000001')
    const list = await screen.findByRole('group', { name: 'Possible duplicates' })
    expect(list).toHaveTextContent('Test Patient One')
    expect(list).toHaveTextContent(/Same mobile/)
    expect(within(list).queryByRole('button', { name: 'Different person: save as new' })).not.toBeInTheDocument()
    expect(callsTo(f, 'POST', '/patients/duplicates').at(-1)!.body).toMatchObject({ mobile: '9000000001' })
  })

  it('shows another registration error without losing what was typed', async () => {
    receptionApi(FULL, on('POST', '/patients', () => failure(409, 'patient_number_in_use', 'The next number of the Patient number series is already in use.')))
    renderApp('/reception/register')
    await newPatientForm()
    await fillRequired()
    await save()
    expect(await screen.findByText(/already in use/)).toBeInTheDocument()
    expect(screen.getByLabelText(/^Full name/)).toHaveValue('Test Patient Three')
  })
})

describe('New visit dialog', () => {
  it('previews the charges for the patient and opens the visit with a request id', async () => {
    const f = receptionApi(FULL, on('POST', '/patients/101/visits', () => json(201, { visit: { id: 502 }, slip: SLIP })))
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'New visit for Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'New visit · Test Patient One' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Doctor/), 'Dr. Test Doctor')
    const charges = await within(dialog).findByRole('group', { name: 'Charges due' })
    await waitFor(() => expect(charges).toHaveTextContent(/500\.00/))
    expect(callsTo(f, 'POST', '/visits/charges').at(-1)!.body).toEqual({ doctor_id: 21, patient_id: 101 })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Open visit' }))
    const slip = await screen.findByRole('dialog', { name: 'OP slip' })
    expect(slip).toHaveTextContent('OP000013')
    const [call] = callsTo(f, 'POST', '/patients/101/visits')
    expect(call!.body).toEqual({ doctor_id: 21, department_id: 31, appointment_type_id: 7 })
    expect(call!.headers['Idempotency-Key']).toMatch(/\S{8,}/)
  })

  it('names the doctor when none is chosen, and explains a closed patient', async () => {
    receptionApi(
      FULL,
      on('POST', '/patients/101/visits', (init) =>
        bodyOf(init).doctor_id
          ? failure(409, 'patient_closed', 'This patient was closed as a duplicate.')
          : failure(422, 'required', 'Doctor is required.', 'doctor_id'),
      ),
    )
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'New visit for Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'New visit · Test Patient One' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Open visit' }))
    expect(await within(dialog).findByText('Doctor is required.')).toBeInTheDocument()
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Doctor/), 'Dr. Test Doctor')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Open visit' }))
    expect(await within(dialog).findByText('This patient was closed as a duplicate.')).toBeInTheDocument()
  })

  it('shows an error when the charges cannot be worked out, and closes on Escape', async () => {
    receptionApi(FULL, on('POST', '/visits/charges', () => failure(409, 'doctor_not_at_branch', 'This doctor does not work at this branch.')))
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'New visit for Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'New visit · Test Patient One' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Doctor/), 'Dr. Test Doctor')
    expect(await within(dialog).findByText('This doctor does not work at this branch.')).toBeInTheDocument()
    // The visit form is a side panel: with the doctor chosen, closing asks before it discards.
    await userEvent.keyboard('{Escape}')
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Discard the changes?' })).getByRole('button', { name: 'Discard' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('after a visit is opened', () => {
  it('refreshes the past visits panel and the last visit of the result row', async () => {
    let opened = false
    const NEW_VISIT = { ...VISITS.items[0]!, id: 502, visit_number: 'OP000013' }
    receptionApi(
      FULL,
      on('GET', '/patients/101/visits?page=1', () => json(200, { ...VISITS, items: opened ? [NEW_VISIT, ...VISITS.items] : VISITS.items, total: opened ? 2 : 1 })),
      on('POST', '/patients/search', () =>
        json(200, page([opened ? { ...ONE, last_visit: { visited_at: '2026-12-17T05:00:00Z', doctor: 'Dr. Latest Doctor' } } : ONE])),
      ),
      on('POST', '/patients/101/visits', () => {
        opened = true
        return json(201, { visit: { id: 502 }, slip: SLIP })
      }),
    )
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    const panel = await screen.findByRole('region', { name: 'Patient details' })
    const before = await within(panel).findByRole('table', { name: 'Past visits' })
    expect(before).not.toHaveTextContent('OP000013')
    await userEvent.click(within(panel).getByRole('button', { name: 'New visit' }))
    const dialog = await screen.findByRole('dialog', { name: 'New visit · Test Patient One' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Doctor/), 'Dr. Test Doctor')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Open visit' }))
    await screen.findByRole('dialog', { name: 'OP slip' })
    await waitFor(() => expect(within(panel).getByRole('table', { name: 'Past visits' })).toHaveTextContent('OP000013'))
    const row = within(await results()).getByText('Test Patient One').closest('tr') as HTMLElement
    await waitFor(() => expect(row).toHaveTextContent('Dr. Latest Doctor'))
  })

  it('refreshes the Last visit column of the Patients list after a visit is opened from its details dialog', async () => {
    let opened = false
    receptionApi(
      FULL,
      on('POST', '/patients/search', () =>
        json(200, page([opened ? { ...ONE, last_visit: { visited_at: '2026-12-17T05:00:00Z', doctor: 'Dr. Latest Doctor' } } : ONE])),
      ),
      on('POST', '/patients/101/visits', () => {
        opened = true
        return json(201, { visit: { id: 502 }, slip: SLIP })
      }),
    )
    renderApp('/reception/patients')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    const details = await screen.findByRole('dialog', { name: 'Details · Test Patient One' })
    await userEvent.click(await within(details).findByRole('button', { name: 'New visit' }))
    const dialog = await screen.findByRole('dialog', { name: 'New visit · Test Patient One' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Doctor/), 'Dr. Test Doctor')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Open visit' }))
    await userEvent.click(await within(await screen.findByRole('dialog', { name: 'OP slip' })).findByRole('button', { name: 'Done' }))
    const table = await screen.findByRole('table', { name: 'Patients' })
    await waitFor(() => expect(table).toHaveTextContent('Dr. Latest Doctor'))
  })
})

describe('OP slip', () => {
  async function slipOpen(slip = SLIP) {
    receptionApi(FULL, on('POST', '/patients/101/visits', () => json(201, { visit: { id: 502 }, slip })))
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'New visit for Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'New visit · Test Patient One' })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Doctor/), 'Dr. Test Doctor')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Open visit' }))
    return screen.findByRole('dialog', { name: 'OP slip' })
  }

  it('shows the print header, the patient, the OP number, the visit and the charges due', async () => {
    const slip = await slipOpen()
    for (const text of [
      'Test Clinic', 'Sample header line', '1 Test Road', 'RA-000101', 'Test Patient One', 'OP000013',
      'Dr. Test Doctor', 'Test Department', 'Consultation', '200.00', '500.00',
    ]) {
      expect(slip).toHaveTextContent(text)
    }
    expect(slip.querySelector('[data-paper="A5"]')).not.toBeNull()
  })

  it("prints the server's branch-local date and time, not the browser's zone (Verify R7)", async () => {
    // A branch at UTC+4 (invented): 18:15 UTC is 22:15 there, whatever zone this browser is in.
    const slip = await slipOpen({ ...SLIP, visited_at: '2026-12-17T18:15:00Z', visit_date: '2026-12-17', visit_time: '22:15' })
    expect(slip).toHaveTextContent('17 Dec 2026 · 10:15 pm')
  })

  it('prints through the browser', async () => {
    const print = vi.fn()
    vi.stubGlobal('print', print)
    const slip = await slipOpen()
    await userEvent.click(within(slip).getByRole('button', { name: 'Print' }))
    expect(print).toHaveBeenCalledTimes(1)
  })
})

describe('Reception › Patients', () => {
  it('lists the patients with search, filters and the number shown', async () => {
    const f = receptionApi(ADMIN)
    renderApp('/reception/patients')
    expect(await screen.findByRole('heading', { name: 'Patients' })).toBeInTheDocument()
    const table = await screen.findByRole('table', { name: 'Patients' })
    expect(table).toHaveTextContent('Test Patient One')
    expect(table).toHaveTextContent('RA-000101')
    const chips = screen.getByRole('group', { name: 'Filter' })
    for (const label of ['All', 'New in 30 days', 'Duplicates closed']) {
      expect(within(chips).getByRole('button', { name: new RegExp(`^${label}`) })).toBeInTheDocument()
    }
    expect(callsTo(f, 'POST', '/patients/search')[0]!.body).toEqual({ q: '', filter: 'all', page: 1 })
    await userEvent.click(within(chips).getByRole('button', { name: /^New in 30 days/ }))
    await waitFor(() => expect(callsTo(f, 'POST', '/patients/search').at(-1)!.body.filter).toBe('new_30_days'))
  })

  it('shows closed duplicates under their filter with the patient they were closed into', async () => {
    receptionApi(
      ADMIN,
      on('POST', '/patients/search', (init) =>
        json(
          200,
          page(
            bodyOf(init).filter === 'closed'
              ? [
                  row({ id: 103, patient_number: 'RA-000103', full_name: 'Test Patient Dup', closed_into: { id: 101, patient_number: 'RA-000101', full_name: 'Test Patient One' } }),
                  row({ id: 104, patient_number: 'RA-000104', full_name: 'Test Patient Far', closed_into: null }),
                ]
              : [ONE],
          ),
        ),
      ),
    )
    renderApp('/reception/patients')
    await screen.findByRole('table', { name: 'Patients' })
    await userEvent.click(screen.getByRole('button', { name: /^Duplicates closed/ }))
    const dup = await screen.findByText('Test Patient Dup')
    expect(dup.closest('tr')).toHaveTextContent('kept as RA-000101')
    // A close across branches: the kept patient is not visible to this user (review #47 F3).
    const far = screen.getByText('Test Patient Far').closest('tr') as HTMLElement
    // Neutral wording: the screen cannot know why the kept record is not shown (Verify R8).
    expect(far).toHaveTextContent(/closed as a duplicate of a record you cannot open here/i)
    expect(far).not.toHaveTextContent(/another branch/i)
    expect(far).not.toHaveTextContent('RA-000101')
    expect(within(far).queryByRole('button', { name: /^Edit/ })).not.toBeInTheDocument()
    expect(within(far).getByRole('button', { name: 'Reopen Test Patient Far' })).toBeInTheDocument()
  })

  it('shows a loading state', async () => {
    receptionApi(ADMIN, on('POST', '/patients/search', () => never()))
    renderApp('/reception/patients')
    expect(await screen.findByText('Loading patients…')).toBeInTheDocument()
  })

  it('shows an empty state', async () => {
    receptionApi(ADMIN, on('POST', '/patients/search', () => json(200, page([]))))
    renderApp('/reception/patients')
    expect(await screen.findByText('No patients found')).toBeInTheDocument()
  })

  it('shows an error state', async () => {
    receptionApi(ADMIN, on('POST', '/patients/search', () => failure(500, 'server_error', 'The server had a problem.')))
    renderApp('/reception/patients')
    expect(await screen.findByText('The server had a problem.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('pages through the list', async () => {
    const f = receptionApi(ADMIN, on('POST', '/patients/search', () => json(200, page([ONE], 45))))
    renderApp('/reception/patients')
    expect(await screen.findByText(/Page 1 of 3/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/patients/search').at(-1)!.body.page).toBe(2))
  })

  it('a viewer sees details only', async () => {
    receptionApi([VIEW])
    renderApp('/reception/patients')
    const table = await screen.findByRole('table', { name: 'Patients' })
    expect(within(table).getByRole('button', { name: 'Details of Test Patient One' })).toBeInTheDocument()
    expect(within(table).queryByRole('button', { name: /^Edit/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Register patient' })).not.toBeInTheDocument()
  })

  it('reception can edit but not close', async () => {
    receptionApi(FULL)
    renderApp('/reception/patients')
    const table = await screen.findByRole('table', { name: 'Patients' })
    expect(within(table).getByRole('button', { name: 'Edit Test Patient One' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Register patient' })).toBeInTheDocument()
    expect(within(table).queryByRole('button', { name: /as duplicate/ })).not.toBeInTheDocument()
  })

  it('hides Close as duplicate when the Settings switch is off', async () => {
    receptionApi(ADMIN, on('GET', '/reception/options', () => json(200, { ...OPTIONS, close_duplicates: false })))
    renderApp('/reception/patients')
    const table = await screen.findByRole('table', { name: 'Patients' })
    expect(within(table).getByRole('button', { name: 'Edit Test Patient One' })).toBeInTheDocument()
    await waitFor(() => expect(within(table).queryByRole('button', { name: /as duplicate/ })).not.toBeInTheDocument())
  })

  it('opens the details in a dialog', async () => {
    receptionApi(ADMIN)
    renderApp('/reception/patients')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Details · Test Patient One' })
    expect(await within(dialog).findByRole('table', { name: 'Past visits' })).toBeInTheDocument()
    expect(await within(dialog).findByText('1 Test Lane')).toBeInTheDocument()
  })

  it('says neutrally that the kept record cannot be opened here when the details have no link (Verify R8)', async () => {
    receptionApi(ADMIN, on('GET', '/patients/101', () => json(200, { ...CLOSED, closed_into: null })))
    renderApp('/reception/patients')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Details · Test Patient One' })
    expect(await within(dialog).findByText(/closed as a duplicate of a record you cannot open here/i)).toBeInTheDocument()
    expect(dialog).not.toHaveTextContent(/another branch/i)
    expect(within(dialog).queryByRole('button', { name: 'New visit' })).not.toBeInTheDocument()
  })
})

describe('edit dialog', () => {
  async function openEdit(...overrides: Route[]) {
    const f = receptionApi(FULL, ...overrides)
    renderApp('/reception/patients')
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit details · RA-000101' })
    await waitFor(() => expect(within(dialog).getByLabelText(/^Mobile/)).toHaveValue('+919000000001'))
    return { f, dialog }
  }
  const saveChanges = (dialog: HTMLElement) => userEvent.click(within(dialog).getByRole('button', { name: 'Save changes' }))
  async function typeMobile(dialog: HTMLElement, value: string) {
    const mobile = within(dialog).getByLabelText(/^Mobile/)
    await userEvent.clear(mobile)
    await userEvent.type(mobile, value)
    return mobile
  }

  it('loads the details and sends only the changed fields with the version', async () => {
    const { f, dialog } = await openEdit(on('PATCH', '/patients/101', () => json(200, { ...DETAILS, mobile: '+919000000055', version: 4 })))
    expect(within(dialog).getByLabelText(/^Full name/)).toHaveValue('Test Patient One')
    expect(within(dialog).getByLabelText(/^Gender/)).toHaveValue('1')
    await typeMobile(dialog, '9000000055')
    await saveChanges(dialog)
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(callsTo(f, 'PATCH', '/patients/101')[0]!.body).toEqual({ mobile: '9000000055', version: 3 })
    expect(await screen.findByText(/Details of RA-000101 saved/)).toBeInTheDocument()
  })

  it('says so and sends nothing when nothing changed', async () => {
    const { f, dialog } = await openEdit()
    await saveChanges(dialog)
    expect(await within(dialog).findByText('Nothing changed.')).toBeInTheDocument()
    expect(callsTo(f, 'PATCH', '/patients/101')).toHaveLength(0)
  })

  it('refuses an outdated copy with the server message and offers the latest details', async () => {
    let latest = false
    const { f, dialog } = await openEdit(
      on('GET', '/patients/101', () => json(200, latest ? { ...DETAILS, version: 4, full_name: 'Test Patient Renamed' } : DETAILS)),
      on('PATCH', '/patients/101', () => failure(409, 'stale_record', 'This record was changed by someone else. Reload it and try again.')),
    )
    const name = within(dialog).getByLabelText(/^Full name/)
    await userEvent.clear(name)
    await userEvent.type(name, 'Typed Over')
    await saveChanges(dialog)
    expect(await within(dialog).findByText(/changed by someone else/)).toBeInTheDocument()
    latest = true
    await userEvent.click(within(dialog).getByRole('button', { name: 'Load the latest details' }))
    await waitFor(() => expect(within(dialog).getByLabelText(/^Full name/)).toHaveValue('Test Patient Renamed'))
    expect(callsTo(f, 'PATCH', '/patients/101')).toHaveLength(1)
  })

  it('names a field the server refuses', async () => {
    const { dialog } = await openEdit(
      on('PATCH', '/patients/101', () => failure(422, 'invalid_mobile', 'Enter a 10-digit mobile number, or + and the country code.', 'mobile')),
    )
    const mobile = await typeMobile(dialog, '123')
    await saveChanges(dialog)
    expect(await within(dialog).findByText(/Enter a 10-digit mobile number/)).toBeInTheDocument()
    expect(mobile).toHaveAttribute('aria-invalid', 'true')
  })

  it('lists the patients that share a changed mobile and saves on confirmation', async () => {
    let calls = 0
    const { f, dialog } = await openEdit(
      on('PATCH', '/patients/101', () => {
        calls += 1
        return calls === 1
          ? failure(409, 'possible_duplicates', 'Possible duplicates.', null, { items: [{ ...TWO, reasons: ['same_mobile'] }] })
          : json(200, { ...DETAILS, version: 4 })
      }),
    )
    await typeMobile(dialog, '9000000002')
    await saveChanges(dialog)
    const list = await within(dialog).findByRole('group', { name: 'Possible duplicates' })
    expect(list).toHaveTextContent('Test Patient Two')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Different person: save anyway' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(callsTo(f, 'PATCH', '/patients/101')[1]!.body).toEqual({ mobile: '9000000002', version: 3, confirm_new: true })
  })

  it('shows the server message for a closed patient', async () => {
    const { dialog } = await openEdit(on('PATCH', '/patients/101', () => failure(409, 'patient_closed', 'This patient was closed as a duplicate.')))
    await userEvent.type(within(dialog).getByLabelText(/^Full name/), ' X')
    await saveChanges(dialog)
    expect(await within(dialog).findByText('This patient was closed as a duplicate.')).toBeInTheDocument()
  })
})

describe('close as duplicate and reopen', () => {
  async function openClose(...overrides: Route[]) {
    const f = receptionApi(ADMIN, ...overrides)
    renderApp('/reception/patients')
    await userEvent.click(await screen.findByRole('button', { name: 'Close Test Patient One as duplicate' }))
    const dialog = await screen.findByRole('dialog', { name: 'Close duplicate · Test Patient One' })
    return { f, dialog }
  }
  const KEEP = 'Test Patient Two · RA-000102 · +919000000002'
  async function chooseAndClose(dialog: HTMLElement) {
    await within(dialog).findByRole('option', { name: KEEP })
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Record to keep/), KEEP)
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Registered twice')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close this record' }))
  }

  it('finds the record to keep, leaves out the record itself and closes with the version and reason', async () => {
    const { f, dialog } = await openClose(on('POST', '/patients/101/close', () => json(200, CLOSED)))
    await within(dialog).findByRole('option', { name: KEEP })
    expect(within(dialog).queryByRole('option', { name: /Test Patient One/ })).not.toBeInTheDocument()
    expect(callsTo(f, 'POST', '/patients/search').at(-1)!.body.q).toBe('+919000000001')
    await chooseAndClose(dialog)
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(callsTo(f, 'POST', '/patients/101/close')[0]!.body).toEqual({ kept_patient_id: 102, reason: 'Registered twice', version: 3 })
    expect(await screen.findByText(/RA-000101 closed; RA-000102 is the record to use/)).toBeInTheDocument()
  })

  it('names the record to keep and the reason when they are missing', async () => {
    const { dialog } = await openClose(
      on('POST', '/patients/101/close', (init) =>
        bodyOf(init).kept_patient_id == null
          ? failure(422, 'required', 'The patient to keep is required.', 'kept_patient_id')
          : failure(422, 'required', 'Reason is required.', 'reason'),
      ),
    )
    await within(dialog).findByRole('option', { name: KEEP })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close this record' }))
    expect(await within(dialog).findByText('The patient to keep is required.')).toBeInTheDocument()
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Record to keep/), KEEP)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close this record' }))
    expect(await within(dialog).findByText('Reason is required.')).toBeInTheDocument()
  })

  it('explains a refusal because other records were closed into this one, without naming anyone', async () => {
    const { dialog } = await openClose(
      on('POST', '/patients/101/close', () =>
        failure(409, 'patient_has_duplicates', 'Other records were closed into this patient. Reopen them, or close them into the patient to keep, first.'),
      ),
    )
    await chooseAndClose(dialog)
    const alert = await within(dialog).findByRole('alert')
    expect(alert).toHaveTextContent(/Other records were closed into this patient/)
    expect(alert).toHaveTextContent(/branch you cannot see/i)
  })

  it('shows the message for an outdated copy and keeps the dialog open', async () => {
    const { dialog } = await openClose(
      on('POST', '/patients/101/close', () => failure(409, 'stale_record', 'This record was changed by someone else. Reload it and try again.')),
    )
    await chooseAndClose(dialog)
    expect(await within(dialog).findByText(/changed by someone else/)).toBeInTheDocument()
    expect(screen.getByRole('dialog', { name: 'Close duplicate · Test Patient One' })).toBeInTheDocument()
  })

  it('reopens a closed record with its version', async () => {
    const f = receptionApi(
      ADMIN,
      on('POST', '/patients/search', (init) => json(200, page(bodyOf(init).filter === 'closed' ? [row({ closed_into: KEPT })] : [ONE]))),
      on('GET', '/patients/101', () => json(200, CLOSED)),
      on('POST', '/patients/101/reopen', () => json(200, DETAILS)),
    )
    renderApp('/reception/patients')
    await userEvent.click(await screen.findByRole('button', { name: /^Duplicates closed/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Reopen Test Patient One' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reopen · Test Patient One' })
    await waitFor(() => expect(within(dialog).getByRole('button', { name: 'Reopen this record' })).toBeEnabled())
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reopen this record' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(callsTo(f, 'POST', '/patients/101/reopen')[0]!.body).toEqual({ version: 3 })
    expect(await screen.findByText(/RA-000101 reopened/)).toBeInTheDocument()
  })
})
