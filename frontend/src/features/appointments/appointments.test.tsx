import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-08-T4 (Master PRD F-08-T05; PRD #55 req. 1 to 4, 11 to 15, 17, 20, 21): Reception › Appointments:
// the day grid, the booking and appointment dialogs, Arrived today, Missed, Needs attention, and
// Holidays and leave with the clash dialog. Invented data only.

const VIEW = 'appointments.view'
const MANAGE = 'appointments.manage'
const SCHEDULE = 'appointments.schedule.manage'
const PATIENTS = 'patients.view'
const REGISTER = 'patients.manage'
const TODAY = '2026-12-18'

const OPTIONS = {
  branches: [
    {
      id: 11, code: 'TB1', name: 'Test Branch One', journeys_enabled: true,
      doctors: [
        { id: 21, name: 'Dr. Test Doctor' },
        { id: 22, name: 'Dr. Other Doctor' },
      ],
    },
    { id: 12, code: 'TB2', name: 'Test Branch Two', journeys_enabled: true, doctors: [{ id: 23, name: 'Dr. Second Branch' }] },
  ],
  active_branch_id: 11,
  journeys_enabled: true,
  today: TODAY,
  appointment_types: [
    { id: 7, name: 'Consultation', system_code: 'consultation', needs_journey: false, counts_as_session: false },
    { id: 8, name: 'Follow-up', system_code: null, needs_journey: true, counts_as_session: true },
  ],
  default_appointment_type_id: 7,
  sources: [
    { value: 'walk_in', label: 'Walk-in' },
    { value: 'phone', label: 'Phone' },
    { value: 'website', label: 'Website' },
    { value: 'whatsapp', label: 'WhatsApp' },
    { value: 'other', label: 'Other' },
  ],
  overbooking: false,
  can_overbook: false,
  missed_cutoff: 'end_of_day',
}
const OVERBOOKABLE = { ...OPTIONS, overbooking: true, can_overbook: true }

const REG_OPTIONS = {
  genders: [{ id: 1, name: 'Female', system_code: null }],
  enquiry_sources: [{ id: 5, name: 'Walk-in', system_code: null }],
  referral_agents: [],
  countries: [{ id: 1, name: 'India', system_code: null }],
  appointment_types: [{ id: 7, name: 'Consultation', system_code: 'consultation' }],
  doctors: [{ id: 21, name: 'Dr. Test Doctor', department_id: null }],
  departments: [],
  page_size: 20,
  close_duplicates: true,
}

const appt = (over: Record<string, unknown> = {}) => ({
  id: 301, branch_id: 11, doctor_id: 21, doctor: 'Dr. Test Doctor', patient_id: 101, patient_name: 'Test Patient One',
  patient_number: 'RA-000101', appointment_type_id: 7, appointment_type: 'Consultation', local_date: TODAY, start: '09:00',
  end: '09:15', starts_at: '2026-12-18T03:30:00Z', ends_at: '2026-12-18T03:45:00Z', status: 'scheduled', missed_pending: false,
  source: 'phone', overbooked: false, note: null, version: 1, clash: null, rebooked_from_id: null, visit_id: null,
  arrived_at: null, missed_at: null, journey_id: null, journey: null, ...over,
})
const slot = (start: string, end: string, state: string, ids: number[] = [], block: unknown = null) => ({
  start, end, minutes: 15, state, appointment_ids: ids, block,
})
const DAY = {
  date: TODAY, today: TODAY, branch_id: 11, holiday: null,
  columns: [
    { doctor_id: 21, doctor: 'Dr. Test Doctor', slots: [slot('09:00', '09:15', 'taken', [301]), slot('09:15', '09:30', 'free'), slot('09:30', '09:45', 'past')] },
    { doctor_id: 22, doctor: 'Dr. Other Doctor', slots: [slot('09:00', '09:15', 'leave', [], { kind: 'leave', id: 5, name: null }), slot('09:15', '09:30', 'free')] },
  ],
  appointments: [appt()],
  cancelled: [] as unknown[],
  leave: [] as unknown[],
}
const SLOTS = {
  doctor_id: 21, doctor: 'Dr. Test Doctor', branch_id: 11, date: TODAY,
  slots: [slot('09:00', '09:15', 'taken', [301]), slot('09:15', '09:30', 'free'), slot('09:30', '09:45', 'free'), slot('09:45', '10:00', 'past')],
}
const PATIENT_ROW = {
  id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', age: 36, dob_is_estimated: false,
  gender: 'Female', mobile: '+919000000001', branch_id: 11, registered_at: '2026-11-01T04:00:00Z', last_visit: null, closed_into: null,
}
const SLIP = {
  header: { branch_id: 11, name: 'Test Clinic', logo_file_id: null, header_lines: [], address: null, phone: null, email: null, gstin: null, drug_licence_numbers: null },
  paper_size: 'A5', visit_id: 502, patient_id: 101, patient_number: 'RA-000101', title: null, full_name: 'Test Patient One', age: 36,
  gender: 'Female', mobile: '+919000000001', visit_number: 'OP000013', visited_at: '2026-12-18T04:00:00Z', visit_date: TODAY,
  visit_time: '09:00', doctor: 'Dr. Test Doctor', department: null, visit_type: 'Consultation', registration_fee_due: '200.00',
  registration_fee_note: null, consultation_fee_due: '500.00', consultation_fee_note: null,
}
const EVENTS = [
  { id: 2, kind: 'rescheduled', at: '2026-12-17T05:00:00Z', user_id: 1, user: 'Test Admin', from_date: '2026-12-17', from_start: '10:00', to_date: TODAY, to_start: '09:00', from_doctor: 'Dr. Test Doctor', to_doctor: 'Dr. Test Doctor', overbooked: false, visit_id: null, reason: 'Patient asked', cutoff_at: null },
  { id: 1, kind: 'booked', at: '2026-12-16T05:00:00Z', user_id: 1, user: 'Test Admin', from_date: null, from_start: null, to_date: '2026-12-17', to_start: '10:00', from_doctor: null, to_doctor: 'Dr. Test Doctor', overbooked: false, visit_id: null, reason: null, cutoff_at: null },
]

const failure = (status: number, code: string, message: string, field: string | null = null, details?: unknown) =>
  json(status, { error: { code, message, field, request_id: 'r1', ...(details ? { details } : {}) } })
const signedIn = (permissions: string[]): Route => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
const never = (): Response => new Promise<Response>(() => {}) as unknown as Response
/** A route that matches a path with or without a query string. */
const at =
  (method: string, path: string, answer: (init: RequestInit, url: string) => Response): Route =>
  (url, init) =>
    (init.method ?? 'GET') === method && (url === `/api/v1${path}` || url.startsWith(`/api/v1${path}?`)) ? answer(init, url) : undefined

/** Sets a date or time input as a user would: the browser's own value, then the input event. */
function setValue(input: HTMLElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set
  setter?.call(input, value)
  input.dispatchEvent(new Event('input', { bubbles: true }))
}

const READ = [VIEW, PATIENTS]
const DESK = [VIEW, MANAGE, PATIENTS, REGISTER]
const MANAGER = [VIEW, SCHEDULE, PATIENTS]

function apptApi(permissions: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    at('GET', '/appointments/options', () => json(200, OPTIONS)),
    at('GET', '/appointments/day', () => json(200, DAY)),
    at('GET', '/appointments/slots', () => json(200, SLOTS)),
    at('GET', '/appointments/arrived', () => json(200, { date: TODAY, branch_id: 11, items: [] })),
    at('GET', '/appointments/missed', () => json(200, { from: '2026-12-12', to: TODAY, branch_id: 11, items: [] })),
    at('GET', '/appointments/attention', () => json(200, { items: [] })),
    at('GET', '/appointments/holidays', () => json(200, { items: [] })),
    at('GET', '/appointments/leave', () => json(200, { items: [] })),
    at('GET', '/journeys/active', () => json(200, { items: [] })),
    on('GET', '/appointments/301', () => json(200, { appointment: appt(), events: EVENTS })),
    on('GET', '/reception/options', () => json(200, REG_OPTIONS)),
    on('POST', '/patients/search', () => json(200, { items: [PATIENT_ROW], total: 1, page: 1, page_size: 20 })),
    on('POST', '/patients/duplicates', () => json(200, { items: [] })),
  )
}

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

const grid = () => screen.findByRole('grid', { name: 'Day view' })
const dayCalls = (fetch: ReturnType<typeof fakeFetch>) =>
  fetch.mock.calls.filter(([u]) => String(u).startsWith('/api/v1/appointments/day')).length

describe('menu and permissions', () => {
  it('shows Appointments to a user with appointments.view, at Reception', async () => {
    apptApi(READ)
    renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByRole('link', { name: 'Appointments' })).toHaveAttribute('href', '/reception/appointments')
  })

  it('leaves the entry and the screen out without appointments.view', async () => {
    fakeFetch(signedIn(['patients.view']))
    renderApp('/reception/appointments')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).queryByRole('link', { name: 'Appointments' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Appointments' })).not.toBeInTheDocument()
    expect(screen.getByText('This page does not exist')).toBeInTheDocument()
  })

  it('a viewer sees the grid and an appointment but no booking or change action', async () => {
    apptApi(READ)
    renderApp('/reception/appointments')
    const g = await grid()
    expect(within(g).queryByRole('button', { name: /^Book / })).not.toBeInTheDocument()
    await userEvent.click(within(g).getByRole('button', { name: /^Appointment 09:00, Scheduled/ }))
    const dialog = await screen.findByRole('dialog', { name: 'Test Patient One · 09:00' })
    await within(dialog).findByText('Patient asked')
    expect(within(dialog).queryByRole('button', { name: 'Reschedule' })).not.toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'Cancel appointment' })).not.toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'Mark arrived' })).not.toBeInTheDocument()
  })

  it('shows the five views as tabs', async () => {
    apptApi(READ)
    renderApp('/reception/appointments')
    const nav = await screen.findByRole('navigation', { name: 'Appointment views' })
    expect(within(nav).getAllByRole('link').map((l) => l.textContent)).toEqual(['Day', 'Arrived today', 'Missed', 'Needs attention', 'Holidays and leave'])
    expect(within(nav).getByRole('link', { name: 'Day' })).toHaveAttribute('aria-current', 'page')
  })
})

describe('the day grid', () => {
  it('shows a column per doctor with free and booked slots named for a screen reader', async () => {
    apptApi(DESK)
    renderApp('/reception/appointments')
    const g = await grid()
    expect(within(g).getByRole('columnheader', { name: 'Dr. Test Doctor' })).toBeInTheDocument()
    expect(within(g).getByRole('columnheader', { name: 'Dr. Other Doctor' })).toBeInTheDocument()
    expect(within(g).getByRole('button', { name: 'Book Dr. Test Doctor at 09:15' })).toHaveTextContent('+ Book')
    expect(within(g).getByRole('button', { name: 'Book Dr. Other Doctor at 09:15' })).toBeInTheDocument()
    const booked = within(g).getByRole('button', { name: 'Appointment 09:00, Scheduled, Test Patient One' })
    expect(booked).toHaveTextContent('Test Patient One')
    expect(booked).toHaveTextContent('Consultation')
    expect(screen.getByText(/18 Dec 2026/)).toBeInTheDocument()
  })

  it('shows a past slot and a leave slot as blocked, not as buttons', async () => {
    apptApi(DESK)
    renderApp('/reception/appointments')
    const g = await grid()
    expect(within(g).getByLabelText('09:30 has passed')).toBeInTheDocument()
    expect(within(g).queryByRole('button', { name: /09:30 has passed/ })).not.toBeInTheDocument()
    expect(within(g).getByLabelText('09:00 blocked: Leave')).toHaveTextContent('Leave')
    expect(within(g).queryByRole('button', { name: 'Book Dr. Other Doctor at 09:00' })).not.toBeInTheDocument()
  })

  it('shows a slot taken by the doctor at another branch as taken, with no patient (Verify R4)', async () => {
    const away = { ...slot('09:15', '09:30', 'taken'), other_branch_ids: [901] }
    const day = { ...DAY, columns: [{ ...DAY.columns[0]!, slots: [DAY.columns[0]!.slots[0]!, away] }, DAY.columns[1]!] }
    apptApi(DESK, at('GET', '/appointments/day', () => json(200, day)))
    renderApp('/reception/appointments')
    const g = await grid()
    expect(within(g).getByLabelText('09:15 taken at another branch')).toHaveTextContent('Taken (other branch)')
    expect(within(g).queryByRole('button', { name: 'Book Dr. Test Doctor at 09:15' })).not.toBeInTheDocument()
  })

  it('names the clinic holiday and marks a clashing appointment as needing attention', async () => {
    const holiday = { ...DAY, holiday: { id: 4, name: 'Invented Festival' }, appointments: [appt({ clash: { kind: 'holiday', id: 4, name: 'Invented Festival' } })] }
    apptApi(DESK, at('GET', '/appointments/day', () => json(200, holiday)))
    renderApp('/reception/appointments')
    const g = await grid()
    expect(screen.getByText(/Clinic holiday: Invented Festival/)).toBeInTheDocument()
    expect(within(g).getByRole('button', { name: /^Appointment 09:00, Scheduled/ })).toHaveTextContent('Needs attention')
  })

  it('shows a missed-on-read appointment as Missed', async () => {
    const day = { ...DAY, appointments: [appt({ status: 'missed', missed_pending: true })] }
    apptApi(DESK, at('GET', '/appointments/day', () => json(200, day)))
    renderApp('/reception/appointments')
    expect(await screen.findByRole('button', { name: 'Appointment 09:00, Missed, Test Patient One' })).toBeInTheDocument()
  })

  it('moves with the previous and next day buttons, Today and the date picker', async () => {
    const fetch = apptApi(DESK)
    renderApp('/reception/appointments')
    await grid()
    const asked = (date: string) => fetch.mock.calls.some(([u]) => String(u) === `/api/v1/appointments/day?date=${date}`)
    await userEvent.click(screen.getByRole('button', { name: 'Next day' }))
    await waitFor(() => expect(asked('2026-12-19')).toBe(true))
    await userEvent.click(screen.getByRole('button', { name: 'Previous day' }))
    await userEvent.click(screen.getByRole('button', { name: 'Previous day' }))
    await waitFor(() => expect(asked('2026-12-17')).toBe(true))
    await userEvent.click(screen.getByRole('button', { name: 'Today' }))
    const picker = screen.getByLabelText('Date')
    await waitFor(() => expect(picker).toHaveValue(TODAY))
    setValue(picker, '2027-01-04')
    await waitFor(() => expect(asked('2027-01-04')).toBe(true))
  })

  it('shows loading, empty and error states, and retries', async () => {
    apptApi(DESK, at('GET', '/appointments/day', never))
    renderApp('/reception/appointments')
    expect(await screen.findByText('Loading the day…')).toBeInTheDocument()
    vi.unstubAllGlobals()

    let calls = 0
    apptApi(DESK, at('GET', '/appointments/day', () => (++calls === 1 ? failure(500, 'server_error', 'The server had a problem.') : json(200, { ...DAY, columns: [], appointments: [] }))))
    renderApp('/reception/appointments')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server had a problem.')
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('No doctor works on this day')).toBeInTheDocument()
  })

  it("lists the day's cancelled appointments under the grid", async () => {
    const day = { ...DAY, cancelled: [appt({ id: 302, status: 'cancelled', patient_name: 'Test Patient Two', start: '09:30' })] }
    apptApi(DESK, at('GET', '/appointments/day', () => json(200, day)))
    renderApp('/reception/appointments')
    const table = await screen.findByRole('table', { name: 'Cancelled appointments' })
    expect(within(table).getByText('Test Patient Two')).toBeInTheDocument()
  })

  it('opens the booking dialog from a free slot with Enter', async () => {
    apptApi(DESK)
    renderApp('/reception/appointments')
    const g = await grid()
    within(g).getByRole('button', { name: 'Book Dr. Test Doctor at 09:15' }).focus()
    await userEvent.keyboard('{Enter}')
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    expect(within(dialog).getByLabelText('Doctor')).toHaveValue('21')
    expect(within(dialog).getByLabelText('Date')).toHaveValue(TODAY)
    await waitFor(() => expect(within(dialog).getByLabelText('Time')).toHaveValue('09:15'))
  })
})

/** Opens the booking dialog from a free slot of the first doctor and waits for the slot list. */
async function openBooking() {
  const g = await grid()
  await userEvent.click(within(g).getByRole('button', { name: 'Book Dr. Test Doctor at 09:15' }))
  const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
  await waitFor(() => expect(within(dialog).getByLabelText('Time')).toHaveValue('09:15'))
  return dialog
}
async function choosePatient(dialog: HTMLElement) {
  await userEvent.type(within(dialog).getByRole('searchbox', { name: 'Find a patient' }), 'Test')
  await userEvent.click(await within(dialog).findByRole('button', { name: 'Choose Test Patient One' }))
}

describe('the booking dialog', () => {
  it('books an existing patient in the chosen slot with one request id, then shows the day again', async () => {
    const fetch = apptApi(DESK, on('POST', '/appointments', () => json(201, { appointment: appt({ id: 310, start: '09:15' }), visit: null, slip: null, patient: null })))
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await choosePatient(dialog)
    expect(within(dialog).getByLabelText('Location')).toHaveValue('11')
    expect(within(dialog).getByLabelText('Type')).toHaveValue('7')
    await userEvent.selectOptions(within(dialog).getByLabelText('Source'), 'phone')
    await userEvent.type(within(dialog).getByLabelText('Note'), 'Prefers the morning')
    const before = dayCalls(fetch)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Book appointment' })).not.toBeInTheDocument())
    const [call] = callsTo(fetch, 'POST', '/appointments')
    expect(call?.body).toEqual({
      branch_id: 11, patient_id: 101, doctor_id: 21, appointment_type_id: 7, date: TODAY, start_time: '09:15', source: 'phone', note: 'Prefers the morning',
    })
    expect(call?.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText(/Test Patient One booked for 18 Dec 2026 at 09:15/)).toBeInTheDocument()
    await waitFor(() => expect(dayCalls(fetch)).toBeGreaterThan(before))
  })

  it("needs a patient and shows the server's refusal under the field it names", async () => {
    apptApi(DESK, on('POST', '/appointments', () => failure(422, 'time_past', 'This time has already passed.', 'start_time')))
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    expect(await within(dialog).findByText('Choose a patient.')).toBeInTheDocument()
    await choosePatient(dialog)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    expect(await within(dialog).findByText('This time has already passed.')).toBeInTheDocument()
    expect(within(dialog).getByLabelText('Time')).toHaveAccessibleDescription('This time has already passed.')
  })

  it('offers only the clinic branches and the doctors of the chosen branch', async () => {
    const fetch = apptApi(DESK)
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    const location = within(dialog).getByLabelText('Location')
    expect([...location.querySelectorAll('option')].map((o) => o.textContent)).toEqual(['Test Branch One', 'Test Branch Two'])
    await userEvent.selectOptions(location, '12')
    expect([...within(dialog).getByLabelText('Doctor').querySelectorAll('option')].map((o) => o.textContent)).toEqual(['Choose…', 'Dr. Second Branch'])
    await userEvent.selectOptions(within(dialog).getByLabelText('Doctor'), '23')
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('/appointments/slots?doctor_id=23&date=2026-12-18&branch_id=12'))).toBe(true))
  })

  it('lists the slots of the doctor, with a taken slot marked and not offered when overbooking is off', async () => {
    apptApi(DESK)
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    const options = [...within(dialog).getByLabelText('Time').querySelectorAll('option')]
    expect(options.map((o) => o.textContent)).toEqual(['09:00 · Slot taken', '09:15', '09:30'])
    expect(options[0]).toBeDisabled()
    expect(options[1]).toBeEnabled()
  })

  it('marks a slot taken by the doctor at another branch in the time list (Verify R4)', async () => {
    const slots = { ...SLOTS, slots: [SLOTS.slots[0]!, SLOTS.slots[1]!, { ...slot('09:30', '09:45', 'taken'), other_branch_ids: [901] }] }
    apptApi(DESK, at('GET', '/appointments/slots', () => json(200, slots)))
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    const options = [...within(dialog).getByLabelText('Time').querySelectorAll('option')]
    expect(options.map((o) => o.textContent)).toEqual(['09:00 · Slot taken', '09:15', '09:30 · Slot taken (other branch)'])
    expect(options[2]).toBeDisabled()
  })

  it('answers a slot taken in the meantime with "Slot taken" and loads the slots again', async () => {
    const fetch = apptApi(DESK, on('POST', '/appointments', () => failure(409, 'slot_taken', 'Slot taken', null, { can_overbook: false })))
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await choosePatient(dialog)
    const before = fetch.mock.calls.filter(([u]) => String(u).startsWith('/api/v1/appointments/slots')).length
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    expect(await within(dialog).findByText('Slot taken', { selector: 'span' })).toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'Book one more patient' })).not.toBeInTheDocument()
    await waitFor(() => expect(fetch.mock.calls.filter(([u]) => String(u).startsWith('/api/v1/appointments/slots')).length).toBeGreaterThan(before))
  })

  it('warns before an overbooking and sends it only after the confirmation', async () => {
    let first = true
    const fetch = apptApi(
      DESK,
      at('GET', '/appointments/options', () => json(200, OVERBOOKABLE)),
      on('POST', '/appointments', () => {
        if (first) {
          first = false
          return failure(409, 'slot_taken', 'Slot taken', null, { can_overbook: true })
        }
        return json(201, { appointment: appt({ id: 311, overbooked: true }), visit: null, slip: null, patient: null })
      }),
    )
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    // With overbooking allowed the taken slot can be chosen.
    expect(within(dialog).getByLabelText('Time').querySelector('option')).toBeEnabled()
    await userEvent.selectOptions(within(dialog).getByLabelText('Time'), '09:00')
    await choosePatient(dialog)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    const warning = await within(dialog).findByRole('alert')
    expect(warning).toHaveTextContent('This slot is taken. Book one more patient in it?')
    expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(1)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book one more patient' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(2))
    expect(callsTo(fetch, 'POST', '/appointments')[1]?.body).toMatchObject({ overbook: true, start_time: '09:00' })
    expect(callsTo(fetch, 'POST', '/appointments')[0]?.body).not.toHaveProperty('overbook')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Book appointment' })).not.toBeInTheDocument())
  })

  it('can go back from the overbooking warning, and shows the limit when it is reached', async () => {
    let calls = 0
    apptApi(
      DESK,
      at('GET', '/appointments/options', () => json(200, OVERBOOKABLE)),
      on('POST', '/appointments', () =>
        ++calls <= 2
          ? failure(409, 'slot_taken', 'Slot taken', null, { can_overbook: true })
          : failure(409, 'overbook_limit', 'No more patients can be added to this slot', null, { limit: 1 }),
      ),
    )
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await choosePatient(dialog)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await within(dialog).findByRole('alert')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Back' }))
    expect(within(dialog).queryByText(/Book one more patient in it/)).not.toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await within(dialog).findByRole('alert')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book one more patient' }))
    expect(await within(dialog).findByText('No more patients can be added to this slot')).toBeInTheDocument()
  })

  it('registers a new patient through the same fields, the duplicate list and the confirmation', async () => {
    const dup = { ...PATIENT_ROW, reasons: ['same_mobile'] }
    let calls = 0
    const fetch = apptApi(
      DESK,
      on('POST', '/appointments', () =>
        ++calls === 1
          ? failure(409, 'possible_duplicates', 'Possible duplicates', null, { items: [dup] })
          : json(201, { appointment: appt({ id: 312 }), visit: null, slip: null, patient: { id: 150, patient_number: 'RA-000150', full_name: 'Test Newcomer' } }),
      ),
    )
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await userEvent.click(within(dialog).getByRole('button', { name: 'New patient' }))
    await userEvent.type(await within(dialog).findByLabelText(/^Full name/), 'Test Newcomer')
    await userEvent.type(within(dialog).getByLabelText(/^Mobile/), '9000000001')
    await userEvent.type(within(dialog).getByLabelText(/Age \(years\)/), '30')
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Gender/), '1')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    const list = await within(dialog).findByRole('group', { name: 'Possible duplicates' })
    expect(list).toHaveTextContent('Test Patient One')
    expect(callsTo(fetch, 'POST', '/appointments')[0]?.body).toMatchObject({
      new_patient: { full_name: 'Test Newcomer', mobile: '9000000001', age: 30, gender_id: 1 },
    })
    expect(callsTo(fetch, 'POST', '/appointments')[0]?.body).not.toHaveProperty('patient_id')
    await userEvent.click(within(list).getByRole('button', { name: 'Different person: save as new' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(2))
    expect(callsTo(fetch, 'POST', '/appointments')[1]?.body).toMatchObject({ new_patient: { confirm_new: true, full_name: 'Test Newcomer' } })
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Book appointment' })).not.toBeInTheDocument())
    expect(await screen.findByText(/Test Newcomer booked/)).toBeInTheDocument()
  })

  it('names a refused new-patient field under that field', async () => {
    apptApi(DESK, on('POST', '/appointments', () => failure(422, 'invalid_mobile', 'Enter a valid mobile number.', 'new_patient.mobile')))
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await userEvent.click(within(dialog).getByRole('button', { name: 'New patient' }))
    await userEvent.type(await within(dialog).findByLabelText(/^Full name/), 'Test Newcomer')
    await userEvent.type(within(dialog).getByLabelText(/^Mobile/), '123')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    expect(await within(dialog).findByText('Enter a valid mobile number.')).toBeInTheDocument()
    expect(within(dialog).getByLabelText(/^Mobile/)).toHaveAccessibleDescription('Enter a valid mobile number.')
  })

  it('offers New patient only to a user who may register patients', async () => {
    apptApi([VIEW, MANAGE, PATIENTS])
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    expect(within(dialog).queryByRole('button', { name: 'New patient' })).not.toBeInTheDocument()
  })

  it('books and arrives a walk-in today and shows the OP slip', async () => {
    const fetch = apptApi(DESK, on('POST', '/appointments', () => json(201, { appointment: appt({ status: 'arrived', visit_id: 502 }), visit: { id: 502, visit_number: 'OP000013' }, slip: SLIP, patient: null })))
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await choosePatient(dialog)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book and arrive' }))
    const slip = await screen.findByRole('dialog', { name: 'OP slip' })
    expect(slip).toHaveTextContent('OP000013')
    expect(callsTo(fetch, 'POST', '/appointments')[0]?.body).toMatchObject({ arrive: true, source: 'walk_in' })
  })

  it('offers Book and arrive for today only, and the source follows the date until it is chosen', async () => {
    apptApi(DESK)
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    expect(within(dialog).getByRole('button', { name: 'Book and arrive' })).toBeEnabled()
    expect(within(dialog).getByLabelText('Source')).toHaveValue('walk_in')
    setValue(within(dialog).getByLabelText('Date'), '2026-12-21')
    await waitFor(() => expect(within(dialog).queryByRole('button', { name: 'Book and arrive' })).not.toBeInTheDocument())
    expect(within(dialog).getByLabelText('Source')).toHaveValue('phone')
  })
})

async function openAppointment() {
  const g = await grid()
  await userEvent.click(within(g).getByRole('button', { name: /^Appointment 09:00, Scheduled/ }))
  return screen.findByRole('dialog', { name: 'Test Patient One · 09:00' })
}

describe('the appointment dialog', () => {
  it('shows the details and the history, newest first', async () => {
    apptApi(DESK)
    renderApp('/reception/appointments')
    const dialog = await openAppointment()
    expect(await within(dialog).findByText('Patient asked')).toBeInTheDocument()
    expect(dialog).toHaveTextContent('Dr. Test Doctor')
    expect(dialog).toHaveTextContent('Consultation')
    const history = within(dialog).getByRole('list', { name: 'Appointment history' })
    const items = within(history).getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent('Rescheduled')
    expect(items[0]).toHaveTextContent('10:00')
    expect(items[0]).toHaveTextContent('Test Admin')
    expect(items[1]).toHaveTextContent('Booked')
    expect(within(dialog).getByRole('link', { name: 'Find in Register / search' })).toHaveAttribute('href', '/reception/register')
  })

  it('shows an error state with a retry when the appointment cannot be loaded', async () => {
    let calls = 0
    apptApi(DESK, on('GET', '/appointments/301', () => (++calls === 1 ? failure(500, 'server_error', 'The server had a problem.') : json(200, { appointment: appt(), events: EVENTS }))))
    renderApp('/reception/appointments')
    const dialog = await openAppointment()
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('The server had a problem.')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Patient asked')).toBeInTheDocument()
  })

  it('reschedules to another free slot with the version it loaded and an optional reason', async () => {
    const fetch = apptApi(DESK, on('POST', '/appointments/301/reschedule', () => json(200, { appointment: appt({ start: '09:30', version: 2 }) })))
    renderApp('/reception/appointments')
    const dialog = await openAppointment()
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Reschedule' }))
    await waitFor(() => expect(within(dialog).getByLabelText('Time')).toHaveValue('09:00'))
    await userEvent.selectOptions(within(dialog).getByLabelText('Time'), '09:30')
    await userEvent.type(within(dialog).getByLabelText('Reason (optional)'), 'Patient asked')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Move appointment' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Test Patient One · 09:00' })).not.toBeInTheDocument())
    const [call] = callsTo(fetch, 'POST', '/appointments/301/reschedule')
    expect(call?.body).toEqual({ doctor_id: 21, date: TODAY, start_time: '09:30', reason: 'Patient asked', version: 1 })
    expect(call?.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText(/Appointment moved to 18 Dec 2026 at 09:30/)).toBeInTheDocument()
  })

  it('shows a refusal from an outdated copy and keeps the dialog open', async () => {
    apptApi(DESK, on('POST', '/appointments/301/reschedule', () => failure(409, 'stale_record', 'This record was changed by someone else. Reload it.')))
    renderApp('/reception/appointments')
    const dialog = await openAppointment()
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Reschedule' }))
    await waitFor(() => expect(within(dialog).getByLabelText('Time')).toHaveValue('09:00'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Move appointment' }))
    expect(await within(dialog).findByText(STALE_TEXT)).toBeInTheDocument()
  })

  it('cancels only with a reason', async () => {
    const fetch = apptApi(DESK, on('POST', '/appointments/301/cancel', () => json(200, { appointment: appt({ status: 'cancelled', version: 2 }) })))
    renderApp('/reception/appointments')
    const dialog = await openAppointment()
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Cancel appointment' }))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this appointment' }))
    expect(await within(dialog).findByText('Enter the reason for cancelling.')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/appointments/301/cancel')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Patient is unwell')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this appointment' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments/301/cancel')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments/301/cancel')[0]?.body).toEqual({ reason: 'Patient is unwell', version: 1 })
    expect(await screen.findByText(/Appointment cancelled/)).toBeInTheDocument()
  })

  it('marks arrival, opens the visit and shows the OP slip', async () => {
    const fetch = apptApi(DESK, on('POST', '/appointments/301/arrive', () => json(201, { appointment: appt({ status: 'arrived', visit_id: 502, version: 2 }), visit: { id: 502, visit_number: 'OP000013' }, slip: SLIP })))
    renderApp('/reception/appointments')
    const dialog = await openAppointment()
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Mark arrived' }))
    const slip = await screen.findByRole('dialog', { name: 'OP slip' })
    expect(slip).toHaveTextContent('OP000013')
    expect(callsTo(fetch, 'POST', '/appointments/301/arrive')[0]?.body).toEqual({ version: 1 })
    expect(callsTo(fetch, 'POST', '/appointments/301/arrive')[0]?.headers['Idempotency-Key']).toBeTruthy()
    expect(screen.queryByRole('dialog', { name: 'Test Patient One · 09:00' })).not.toBeInTheDocument()
  })

  it("shows the reason the rules or F-06 gave when arrival is refused", async () => {
    apptApi(DESK, on('POST', '/appointments/301/arrive', () => failure(409, 'switch_branch', "Switch to the appointment's branch to mark arrival")))
    renderApp('/reception/appointments')
    const dialog = await openAppointment()
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Mark arrived' }))
    expect(await within(dialog).findByText("Switch to the appointment's branch to mark arrival")).toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: 'OP slip' })).not.toBeInTheDocument()
  })

  it.each([
    ['arrived', 'Arrived'],
    ['missed', 'Missed'],
  ])('offers no change to a %s appointment', async (status, label) => {
    const row = appt({ status, ...(status === 'missed' ? { missed_pending: true } : {}) })
    apptApi(
      DESK,
      at('GET', '/appointments/day', () => json(200, { ...DAY, appointments: [row] })),
      on('GET', '/appointments/301', () => json(200, { appointment: row, events: EVENTS })),
    )
    renderApp('/reception/appointments')
    const g = await grid()
    await userEvent.click(within(g).getByRole('button', { name: new RegExp(`^Appointment 09:00, ${label}`) }))
    const dialog = await screen.findByRole('dialog', { name: 'Test Patient One · 09:00' })
    await within(dialog).findByText('Patient asked')
    for (const name of ['Reschedule', 'Cancel appointment', 'Mark arrived']) expect(within(dialog).queryByRole('button', { name })).not.toBeInTheDocument()
  })
})

describe('Arrived today', () => {
  const ARRIVED = {
    date: TODAY, branch_id: 11,
    items: [
      appt({ id: 401, status: 'arrived', visit_id: 601, visit_number: 'OP000021', arrival_time: '09:05', appointment_id: 401 }),
      appt({ id: 402, status: 'arrived', patient_name: 'Test Patient Two', visit_id: 602, visit_number: 'OP000022', arrival_time: '09:20', appointment_id: 402 }),
      appt({ id: 403, status: 'arrived', doctor_id: 22, doctor: 'Dr. Other Doctor', patient_name: 'Test Patient Three', visit_id: 603, visit_number: 'OP000023', arrival_time: '09:10', appointment_id: 403 }),
    ],
  }

  it('lists the patients who arrived, one table per doctor', async () => {
    apptApi(READ, at('GET', '/appointments/arrived', () => json(200, ARRIVED)))
    renderApp('/reception/appointments?tab=arrived')
    const first = await screen.findByRole('table', { name: 'Arrived today · Dr. Test Doctor' })
    const rows = within(first).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent('09:05')
    expect(rows[0]).toHaveTextContent('Test Patient One')
    expect(rows[0]).toHaveTextContent('OP000021')
    expect(rows[0]).toHaveTextContent('Consultation')
    const second = screen.getByRole('table', { name: 'Arrived today · Dr. Other Doctor' })
    expect(within(second).getByText('Test Patient Three')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Arrived today' })).toHaveAttribute('aria-current', 'page')
  })

  it('shows empty, loading and error states', async () => {
    apptApi(READ)
    renderApp('/reception/appointments?tab=arrived')
    expect(await screen.findByText('No one has arrived yet today')).toBeInTheDocument()
    vi.unstubAllGlobals()
    apptApi(READ, at('GET', '/appointments/arrived', never))
    renderApp('/reception/appointments?tab=arrived')
    expect(await screen.findByText('Loading who has arrived…')).toBeInTheDocument()
    vi.unstubAllGlobals()
    apptApi(READ, at('GET', '/appointments/arrived', () => failure(500, 'server_error', 'The server had a problem.')))
    renderApp('/reception/appointments?tab=arrived')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server had a problem.')
  })
})

describe('Missed', () => {
  const MISSED = {
    from: '2026-12-12', to: TODAY, branch_id: 11,
    items: [
      appt({ id: 501, status: 'missed', local_date: '2026-12-16', patient_name: 'Test Patient Four', start: '10:00', patient_id: 104 }),
      appt({ id: 502, status: 'missed', missed_pending: true, local_date: '2026-12-17', patient_name: 'Test Patient Five', start: '11:00', patient_id: 105 }),
    ],
  }

  it('lists missed appointments with Rebook and Close, and never Cancel', async () => {
    apptApi(DESK, at('GET', '/appointments/missed', () => json(200, MISSED)))
    renderApp('/reception/appointments?tab=missed')
    const table = await screen.findByRole('table', { name: 'Missed appointments' })
    const row = within(table).getAllByRole('row').filter((r) => r.textContent?.includes('Test Patient Four'))[0]!
    expect(row).toHaveTextContent('16 Dec 2026')
    expect(within(row).getByRole('button', { name: 'Rebook Test Patient Four' })).toBeInTheDocument()
    expect(within(row).getByRole('button', { name: 'Close Test Patient Four' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Cancel/ })).not.toBeInTheDocument()
  })

  it('has no Rebook or Close for a user who cannot manage appointments', async () => {
    apptApi(READ, at('GET', '/appointments/missed', () => json(200, MISSED)))
    renderApp('/reception/appointments?tab=missed')
    const table = await screen.findByRole('table', { name: 'Missed appointments' })
    expect(within(table).queryByRole('button')).not.toBeInTheDocument()
  })

  it('closes a missed appointment with a reason', async () => {
    const fetch = apptApi(DESK, at('GET', '/appointments/missed', () => json(200, MISSED)), on('POST', '/appointments/501/close-missed', () => json(200, { appointment: appt({ id: 501, status: 'missed' }) })))
    renderApp('/reception/appointments?tab=missed')
    await userEvent.click(await screen.findByRole('button', { name: 'Close Test Patient Four' }))
    const dialog = await screen.findByRole('dialog', { name: 'Close · Test Patient Four' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close without rebooking' }))
    expect(await within(dialog).findByText('Enter the reason for closing.')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/appointments/501/close-missed')).toHaveLength(0)
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Patient called to say no')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close without rebooking' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments/501/close-missed')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments/501/close-missed')[0]?.body).toEqual({ reason: 'Patient called to say no', version: 1 })
    expect(callsTo(fetch, 'POST', '/appointments/501/close-missed')[0]?.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByText(/Test Patient Four's missed appointment was closed/)).toBeInTheDocument()
  })

  it('rebooks for the same patient and links the new booking to the missed one', async () => {
    const fetch = apptApi(DESK, at('GET', '/appointments/missed', () => json(200, MISSED)), on('POST', '/appointments', () => json(201, { appointment: appt({ id: 520, rebooked_from_id: 501 }), visit: null, slip: null, patient: null })))
    renderApp('/reception/appointments?tab=missed')
    await userEvent.click(await screen.findByRole('button', { name: 'Rebook Test Patient Four' }))
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    expect(within(dialog).getByText(/Test Patient Four/)).toBeInTheDocument()
    expect(within(dialog).queryByRole('searchbox', { name: 'Find a patient' })).not.toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'New patient' })).not.toBeInTheDocument()
    expect(within(dialog).getByLabelText('Doctor')).toHaveValue('21')
    setValue(within(dialog).getByLabelText('Date'), '2026-12-21')
    await within(dialog).findByRole('option', { name: '09:15' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Time'), '09:15')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments')[0]?.body).toMatchObject({ rebooked_from_id: 501, patient_id: 104, doctor_id: 21, date: '2026-12-21', start_time: '09:15' })
  })

  it('shows empty and error states, and asks again for another range', async () => {
    const fetch = apptApi(READ)
    renderApp('/reception/appointments?tab=missed')
    expect(await screen.findByText('No missed appointments')).toBeInTheDocument()
    setValue(screen.getByLabelText('From'), '2026-12-01')
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('/appointments/missed?from=2026-12-01'))).toBe(true))
    vi.unstubAllGlobals()
    apptApi(READ, at('GET', '/appointments/missed', () => failure(422, 'range_too_long', 'Choose at most 31 days.', 'to')))
    renderApp('/reception/appointments?tab=missed')
    expect(await screen.findByRole('alert')).toHaveTextContent('Choose at most 31 days.')
  })
})

describe('Needs attention', () => {
  const ATTENTION = {
    items: [
      appt({ id: 601, patient_name: 'Test Patient Six', local_date: '2026-12-21', start: '09:00', clash: { kind: 'holiday', id: 4, name: 'Invented Festival' } }),
      appt({ id: 602, patient_name: 'Test Patient Seven', local_date: '2026-12-22', start: '09:30', clash: { kind: 'leave', id: 5, name: null } }),
    ],
  }
  const withDetails = [
    at('GET', '/appointments/attention', () => json(200, ATTENTION)),
    on('GET', '/appointments/601', () => json(200, { appointment: ATTENTION.items[0], events: [] })),
  ]

  it('lists the clashing appointments with Reschedule and Cancel', async () => {
    apptApi(DESK, ...withDetails)
    renderApp('/reception/appointments?tab=attention')
    const table = await screen.findByRole('table', { name: 'Needs attention' })
    const row = within(table).getAllByRole('row').filter((r) => r.textContent?.includes('Test Patient Six'))[0]!
    expect(row).toHaveTextContent('Holiday: Invented Festival')
    expect(row).toHaveTextContent('21 Dec 2026')
    expect(within(table).getAllByRole('row').filter((r) => r.textContent?.includes('Test Patient Seven'))[0]).toHaveTextContent('Leave')
    await userEvent.click(within(row).getByRole('button', { name: 'Reschedule Test Patient Six' }))
    const dialog = await screen.findByRole('dialog', { name: 'Test Patient Six · 09:00' })
    expect(await within(dialog).findByRole('button', { name: 'Move appointment' })).toBeInTheDocument()
  })

  it('opens the cancel form from Cancel', async () => {
    apptApi(DESK, ...withDetails)
    renderApp('/reception/appointments?tab=attention')
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel Test Patient Six' }))
    const dialog = await screen.findByRole('dialog', { name: 'Test Patient Six · 09:00' })
    expect(await within(dialog).findByRole('button', { name: 'Cancel this appointment' })).toBeInTheDocument()
  })

  it('shows empty and error states', async () => {
    apptApi(READ)
    renderApp('/reception/appointments?tab=attention')
    expect(await screen.findByText('Nothing needs attention')).toBeInTheDocument()
    vi.unstubAllGlobals()
    apptApi(READ, at('GET', '/appointments/attention', () => failure(500, 'server_error', 'The server had a problem.')))
    renderApp('/reception/appointments?tab=attention')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server had a problem.')
  })
})

describe('Holidays and leave', () => {
  const HOLIDAY = { id: 4, branch_id: 11, holiday_date: '2026-12-25', name: 'Invented Festival', is_active: true, version: 2 }
  const OFF = { ...HOLIDAY, id: 6, holiday_date: '2026-12-31', name: 'Invented Closure', is_active: false, version: 3 }
  const LEAVE = { id: 5, branch_id: 11, doctor_id: 21, doctor: 'Dr. Test Doctor', date_from: '2026-12-28', date_to: '2026-12-28', from_time: '10:00', to_time: '12:00', reason: 'Invented training', is_active: true, version: 1 }
  const CLASH = appt({ id: 701, patient_name: 'Test Patient Eight', local_date: '2026-12-25', start: '09:30', clash: { kind: 'holiday', id: 4, name: 'Invented Festival' } })
  const lists = [
    at('GET', '/appointments/holidays', () => json(200, { items: [HOLIDAY, OFF] })),
    at('GET', '/appointments/leave', () => json(200, { items: [LEAVE] })),
  ]
  const tables = async () => ({
    holidays: await screen.findByRole('table', { name: 'Clinic holidays' }),
    leave: await screen.findByRole('table', { name: "Doctors' leave" }),
  })

  it('lists holidays and leave with their status, and offers changes to the manager', async () => {
    apptApi(MANAGER, ...lists)
    renderApp('/reception/appointments?tab=schedule')
    const { holidays, leave } = await tables()
    expect(within(holidays).getByText('Invented Festival')).toBeInTheDocument()
    expect(within(holidays).getByText('25 Dec 2026')).toBeInTheDocument()
    expect(within(holidays).getByRole('button', { name: 'Deactivate Invented Festival' })).toBeInTheDocument()
    expect(within(holidays).getByRole('button', { name: 'Reactivate Invented Closure' })).toBeInTheDocument()
    expect(within(holidays).queryByRole('button', { name: /^Delete/ })).not.toBeInTheDocument()
    expect(within(leave).getByText('Dr. Test Doctor')).toBeInTheDocument()
    expect(within(leave).getByText(/10:00.*12:00/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add holiday' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add leave' })).toBeInTheDocument()
  })

  it('shows the lists but no change action without appointments.schedule.manage', async () => {
    apptApi(DESK, ...lists)
    renderApp('/reception/appointments?tab=schedule')
    const { holidays, leave } = await tables()
    expect(within(holidays).queryByRole('button')).not.toBeInTheDocument()
    expect(within(leave).queryByRole('button')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add holiday' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add leave' })).not.toBeInTheDocument()
  })

  it('adds a holiday over booked days and lists the clashes without changing them', async () => {
    const fetch = apptApi(MANAGER, ...lists, on('POST', '/appointments/holidays', () => json(201, { holiday: { ...HOLIDAY, id: 9 }, clashes: [CLASH] })))
    renderApp('/reception/appointments?tab=schedule')
    await tables()
    await userEvent.click(screen.getByRole('button', { name: 'Add holiday' }))
    const form = await screen.findByRole('dialog', { name: 'Add holiday' })
    await userEvent.click(within(form).getByRole('button', { name: 'Save holiday' }))
    expect(await within(form).findByText('Enter the date.')).toBeInTheDocument()
    expect(within(form).getByText('Enter the name.')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/appointments/holidays')).toHaveLength(0)
    setValue(within(form).getByLabelText('Date'), '2026-12-25')
    await userEvent.type(within(form).getByLabelText('Name'), 'Invented Festival')
    await userEvent.click(within(form).getByRole('button', { name: 'Save holiday' }))
    const clash = await screen.findByRole('dialog', { name: 'Appointments affected' })
    expect(callsTo(fetch, 'POST', '/appointments/holidays')[0]?.body).toEqual({ holiday_date: '2026-12-25', name: 'Invented Festival' })
    expect(callsTo(fetch, 'POST', '/appointments/holidays')[0]?.headers['Idempotency-Key']).toBeTruthy()
    expect(clash).toHaveTextContent('Nothing was moved or cancelled')
    const table = within(clash).getByRole('table', { name: 'Clashing appointments' })
    expect(table).toHaveTextContent('Test Patient Eight')
    expect(table).toHaveTextContent('Dr. Test Doctor')
    expect(table).toHaveTextContent('25 Dec 2026')
    expect(table).toHaveTextContent('09:30')
    expect(within(clash).getByRole('link', { name: 'Open Needs attention' })).toHaveAttribute('href', '/reception/appointments?tab=attention')
  })

  it('saves a holiday that clashes with nothing without the clash dialog', async () => {
    apptApi(MANAGER, ...lists, on('POST', '/appointments/holidays', () => json(201, { holiday: { ...HOLIDAY, id: 9 }, clashes: [] })))
    renderApp('/reception/appointments?tab=schedule')
    await tables()
    await userEvent.click(screen.getByRole('button', { name: 'Add holiday' }))
    const form = await screen.findByRole('dialog', { name: 'Add holiday' })
    setValue(within(form).getByLabelText('Date'), '2026-12-25')
    await userEvent.type(within(form).getByLabelText('Name'), 'Invented Festival')
    await userEvent.click(within(form).getByRole('button', { name: 'Save holiday' }))
    expect(await screen.findByText(/Holiday Invented Festival saved/)).toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: 'Appointments affected' })).not.toBeInTheDocument()
  })

  it("shows the server's refusal of a second holiday on one date", async () => {
    apptApi(MANAGER, ...lists, on('POST', '/appointments/holidays', () => failure(409, 'holiday_exists', 'There is already a holiday on this date.', 'holiday_date')))
    renderApp('/reception/appointments?tab=schedule')
    await tables()
    await userEvent.click(screen.getByRole('button', { name: 'Add holiday' }))
    const form = await screen.findByRole('dialog', { name: 'Add holiday' })
    setValue(within(form).getByLabelText('Date'), '2026-12-25')
    await userEvent.type(within(form).getByLabelText('Name'), 'Another')
    await userEvent.click(within(form).getByRole('button', { name: 'Save holiday' }))
    expect(await within(form).findByText('There is already a holiday on this date.')).toBeInTheDocument()
  })

  it('edits a holiday with its version, and deactivates and reactivates with the version', async () => {
    const fetch = apptApi(
      MANAGER, ...lists,
      on('PATCH', '/appointments/holidays/4', () => json(200, { holiday: { ...HOLIDAY, name: 'Renamed Festival', version: 3 }, clashes: [] })),
      on('POST', '/appointments/holidays/4/deactivate', () => json(200, { holiday: { ...HOLIDAY, is_active: false, version: 3 }, clashes: [] })),
      on('POST', '/appointments/holidays/6/reactivate', () => json(200, { holiday: { ...OFF, is_active: true, version: 4 }, clashes: [CLASH] })),
    )
    renderApp('/reception/appointments?tab=schedule')
    const { holidays } = await tables()
    await userEvent.click(within(holidays).getByRole('button', { name: 'Edit Invented Festival' }))
    const form = await screen.findByRole('dialog', { name: 'Edit holiday' })
    const name = within(form).getByLabelText('Name')
    expect(name).toHaveValue('Invented Festival')
    await userEvent.clear(name)
    await userEvent.type(name, 'Renamed Festival')
    await userEvent.click(within(form).getByRole('button', { name: 'Save holiday' }))
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/appointments/holidays/4')).toHaveLength(1))
    expect(callsTo(fetch, 'PATCH', '/appointments/holidays/4')[0]?.body).toEqual({ holiday_date: '2026-12-25', name: 'Renamed Festival', version: 2 })
    await userEvent.click(within(holidays).getByRole('button', { name: 'Deactivate Invented Festival' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments/holidays/4/deactivate')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments/holidays/4/deactivate')[0]?.body).toEqual({ version: 2 })
    await userEvent.click(within(holidays).getByRole('button', { name: 'Reactivate Invented Closure' }))
    // Reactivating lists the clashes again.
    expect(await screen.findByRole('dialog', { name: 'Appointments affected' })).toHaveTextContent('Test Patient Eight')
    expect(callsTo(fetch, 'POST', '/appointments/holidays/6/reactivate')[0]?.body).toEqual({ version: 3 })
  })

  it('adds part-day leave for a doctor', async () => {
    const fetch = apptApi(MANAGER, ...lists, on('POST', '/appointments/leave', () => json(201, { leave: { ...LEAVE, id: 8 }, clashes: [] })))
    renderApp('/reception/appointments?tab=schedule')
    await tables()
    await userEvent.click(screen.getByRole('button', { name: 'Add leave' }))
    const form = await screen.findByRole('dialog', { name: 'Add leave' })
    await userEvent.click(within(form).getByRole('button', { name: 'Save leave' }))
    expect(await within(form).findByText('Choose the doctor.')).toBeInTheDocument()
    expect(within(form).getByText('Enter the first day.')).toBeInTheDocument()
    await userEvent.selectOptions(within(form).getByLabelText('Doctor'), '21')
    setValue(within(form).getByLabelText('From date'), '2026-12-28')
    expect(within(form).queryByLabelText('From time')).not.toBeInTheDocument()
    await userEvent.click(within(form).getByRole('checkbox', { name: 'Part of a day only' }))
    setValue(within(form).getByLabelText('From time'), '10:00')
    setValue(within(form).getByLabelText('To time'), '12:00')
    await userEvent.type(within(form).getByLabelText('Reason'), 'Invented training')
    await userEvent.click(within(form).getByRole('button', { name: 'Save leave' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments/leave')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments/leave')[0]?.body).toEqual({
      doctor_id: 21, date_from: '2026-12-28', date_to: '2026-12-28', from_time: '10:00', to_time: '12:00', reason: 'Invented training',
    })
    expect(await screen.findByText(/Leave for Dr. Test Doctor saved/)).toBeInTheDocument()
  })

  it('adds whole-day leave over booked days and lists the clashes', async () => {
    const fetch = apptApi(MANAGER, ...lists, on('POST', '/appointments/leave', () => json(201, { leave: { ...LEAVE, id: 8, from_time: null, to_time: null }, clashes: [CLASH] })))
    renderApp('/reception/appointments?tab=schedule')
    await tables()
    await userEvent.click(screen.getByRole('button', { name: 'Add leave' }))
    const form = await screen.findByRole('dialog', { name: 'Add leave' })
    await userEvent.selectOptions(within(form).getByLabelText('Doctor'), '21')
    setValue(within(form).getByLabelText('From date'), '2026-12-25')
    setValue(within(form).getByLabelText('To date'), '2026-12-26')
    await userEvent.click(within(form).getByRole('button', { name: 'Save leave' }))
    expect(await screen.findByRole('dialog', { name: 'Appointments affected' })).toHaveTextContent('Test Patient Eight')
    expect(callsTo(fetch, 'POST', '/appointments/leave')[0]?.body).toEqual({ doctor_id: 21, date_from: '2026-12-25', date_to: '2026-12-26' })
  })

  it('edits and deactivates leave with its version', async () => {
    const fetch = apptApi(
      MANAGER, ...lists,
      on('PATCH', '/appointments/leave/5', () => json(200, { leave: { ...LEAVE, reason: 'Changed', version: 2 }, clashes: [] })),
      on('POST', '/appointments/leave/5/deactivate', () => json(200, { leave: { ...LEAVE, is_active: false, version: 2 }, clashes: [] })),
    )
    renderApp('/reception/appointments?tab=schedule')
    const { leave } = await tables()
    await userEvent.click(within(leave).getByRole('button', { name: 'Edit leave of Dr. Test Doctor' }))
    const form = await screen.findByRole('dialog', { name: 'Edit leave' })
    expect(within(form).getByRole('checkbox', { name: 'Part of a day only' })).toBeChecked()
    expect(within(form).getByLabelText('From time')).toHaveValue('10:00')
    await userEvent.click(within(form).getByRole('button', { name: 'Save leave' }))
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/appointments/leave/5')).toHaveLength(1))
    expect(callsTo(fetch, 'PATCH', '/appointments/leave/5')[0]?.body).toMatchObject({ doctor_id: 21, date_from: '2026-12-28', from_time: '10:00', to_time: '12:00', version: 1 })
    await userEvent.click(within(leave).getByRole('button', { name: 'Deactivate leave of Dr. Test Doctor' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments/leave/5/deactivate')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments/leave/5/deactivate')[0]?.body).toEqual({ version: 1 })
  })

  it('shows empty, loading and error states for both lists', async () => {
    apptApi(MANAGER)
    renderApp('/reception/appointments?tab=schedule')
    expect(await screen.findByText('No clinic holidays')).toBeInTheDocument()
    expect(screen.getByText("No doctors' leave")).toBeInTheDocument()
    vi.unstubAllGlobals()
    apptApi(MANAGER, at('GET', '/appointments/holidays', never), at('GET', '/appointments/leave', () => failure(500, 'server_error', 'The server had a problem.')))
    renderApp('/reception/appointments?tab=schedule')
    expect(await screen.findByText('Loading holidays…')).toBeInTheDocument()
    expect(await screen.findByRole('alert')).toHaveTextContent('The server had a problem.')
  })
})

// --- Verify repairs (F-08 Verify; reviews #59 F1, F2, F3, F5) --------------------------------------

const MISSED_ONE = {
  from: '2026-12-12', to: TODAY, branch_id: 11,
  items: [appt({ id: 501, status: 'missed', local_date: '2026-12-16', patient_name: 'Test Patient Four', start: '10:00', patient_id: 104, version: 3 })],
}
const missedCalls = (fetch: ReturnType<typeof fakeFetch>) =>
  fetch.mock.calls.filter(([u, init]) => String(u).startsWith('/api/v1/appointments/missed') && ((init as RequestInit | undefined)?.method ?? 'GET') === 'GET').length
const MISSED_TEXT = 'This appointment was missed. Rebook it from the missed list.'
const NOT_MISSED_TEXT = 'This appointment is no longer in the missed list: it was already rebooked or closed. The list has been refreshed.'

/** Opens the appointment dialog and runs one action up to its request. */
async function runAction(dialog: HTMLElement, action: string) {
  await within(dialog).findByText('Patient asked')
  if (action === 'arrive') return userEvent.click(within(dialog).getByRole('button', { name: 'Mark arrived' }))
  if (action === 'reschedule') {
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reschedule' }))
    await waitFor(() => expect(within(dialog).getByLabelText('Time')).toHaveValue('09:00'))
    return userEvent.click(within(dialog).getByRole('button', { name: 'Move appointment' }))
  }
  await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel appointment' }))
  await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Invented reason')
  return userEvent.click(within(dialog).getByRole('button', { name: 'Cancel this appointment' }))
}

describe('Verify R11: missed and no-longer-missed refusals', () => {
  it.each(['arrive', 'reschedule', 'cancel'])('%s refused as appointment_missed shows why and loads the day and the appointment again', async (action) => {
    const fetch = apptApi(DESK, on('POST', `/appointments/301/${action}`, () => failure(409, 'appointment_missed', MISSED_TEXT)))
    renderApp('/reception/appointments')
    const dialog = await openAppointment()
    await within(dialog).findByText('Patient asked')
    const days = dayCalls(fetch)
    const details = callsTo(fetch, 'GET', '/appointments/301').length
    await runAction(dialog, action)
    expect(await within(dialog).findByText(MISSED_TEXT)).toBeInTheDocument()
    await waitFor(() => expect(callsTo(fetch, 'GET', '/appointments/301').length).toBeGreaterThan(details))
    await waitFor(() => expect(dayCalls(fetch)).toBeGreaterThan(days))
    expect(screen.queryByRole('dialog', { name: 'OP slip' })).not.toBeInTheDocument()
  })

  it('Close refused as appointment_not_missed says so and loads the missed list again', async () => {
    const fetch = apptApi(
      DESK,
      at('GET', '/appointments/missed', () => json(200, MISSED_ONE)),
      on('POST', '/appointments/501/close-missed', () => failure(409, 'appointment_not_missed', 'This appointment is not in the missed list.')),
    )
    renderApp('/reception/appointments?tab=missed')
    await userEvent.click(await screen.findByRole('button', { name: 'Close Test Patient Four' }))
    const dialog = await screen.findByRole('dialog', { name: 'Close · Test Patient Four' })
    const before = missedCalls(fetch)
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Invented reason')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close without rebooking' }))
    expect(await screen.findByText(NOT_MISSED_TEXT)).toBeInTheDocument()
    await waitFor(() => expect(missedCalls(fetch)).toBeGreaterThan(before))
  })

  it('Rebook refused as appointment_not_missed says so and loads the missed list again', async () => {
    const fetch = apptApi(
      DESK,
      at('GET', '/appointments/missed', () => json(200, MISSED_ONE)),
      on('POST', '/appointments', () => failure(409, 'appointment_not_missed', 'This appointment is not in the missed list.')),
    )
    renderApp('/reception/appointments?tab=missed')
    await userEvent.click(await screen.findByRole('button', { name: 'Rebook Test Patient Four' }))
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    setValue(within(dialog).getByLabelText('Date'), '2026-12-21')
    await within(dialog).findByRole('option', { name: '09:15' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Time'), '09:15')
    const before = missedCalls(fetch)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    expect(await within(dialog).findByText(NOT_MISSED_TEXT)).toBeInTheDocument()
    await waitFor(() => expect(missedCalls(fetch)).toBeGreaterThan(before))
  })
})

const STALE_TEXT = 'This appointment was changed by someone else. It has been loaded again: check it and try again.'

describe('Verify R12: an outdated copy is loaded again and can be retried', () => {
  it.each(['arrive', 'reschedule', 'cancel'])('%s refused as stale_record loads the appointment and retries with its new version', async (action) => {
    let refused = false
    const fresh = () => appt({ version: refused ? 2 : 1 })
    const done = action === 'arrive'
      ? { appointment: appt({ status: 'arrived', visit_id: 502, version: 3 }), visit: { id: 502, visit_number: 'OP000013' }, slip: SLIP }
      : { appointment: appt({ status: action === 'cancel' ? 'cancelled' : 'scheduled', version: 3 }) }
    const fetch = apptApi(
      DESK,
      on('GET', '/appointments/301', () => json(200, { appointment: fresh(), events: EVENTS })),
      on('POST', `/appointments/301/${action}`, () => {
        if (refused) return json(action === 'arrive' ? 201 : 200, done)
        refused = true
        return failure(409, 'stale_record', 'This record was changed by someone else. Reload it.')
      }),
    )
    renderApp('/reception/appointments')
    const dialog = await openAppointment()
    await runAction(dialog, action)
    expect(await within(dialog).findByText(STALE_TEXT)).toBeInTheDocument()
    await waitFor(() => expect(callsTo(fetch, 'GET', '/appointments/301').length).toBeGreaterThan(1))
    const again = { arrive: 'Mark arrived', reschedule: 'Move appointment', cancel: 'Cancel this appointment' }[action]!
    await userEvent.click(within(dialog).getByRole('button', { name: again }))
    await waitFor(() => expect(callsTo(fetch, 'POST', `/appointments/301/${action}`)).toHaveLength(2))
    const [first, second] = callsTo(fetch, 'POST', `/appointments/301/${action}`)
    expect(first?.body.version).toBe(1)
    expect(second?.body.version).toBe(2)
    expect(second?.headers['Idempotency-Key']).not.toBe(first?.headers['Idempotency-Key'])
  })
})

describe('Verify R13: Close sends the version of the row', () => {
  it('sends the version the missed list gave, so a stale copy is refused', async () => {
    const fetch = apptApi(
      DESK,
      at('GET', '/appointments/missed', () => json(200, MISSED_ONE)),
      on('POST', '/appointments/501/close-missed', () => json(200, { appointment: appt({ id: 501, status: 'missed', version: 4 }) })),
    )
    renderApp('/reception/appointments?tab=missed')
    await userEvent.click(await screen.findByRole('button', { name: 'Close Test Patient Four' }))
    const dialog = await screen.findByRole('dialog', { name: 'Close · Test Patient Four' })
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Invented reason')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close without rebooking' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments/501/close-missed')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments/501/close-missed')[0]?.body).toEqual({ reason: 'Invented reason', version: 3 })
  })
})

describe('Verify R14: Book and arrive through the overbooking warning', () => {
  it('keeps the arrive flag, so the extra walk-in is booked and marked arrived', async () => {
    let first = true
    const fetch = apptApi(
      DESK,
      at('GET', '/appointments/options', () => json(200, OVERBOOKABLE)),
      on('POST', '/appointments', () => {
        if (first) {
          first = false
          return failure(409, 'slot_taken', 'Slot taken', null, { can_overbook: true })
        }
        return json(201, { appointment: appt({ id: 312, overbooked: true, status: 'arrived', visit_id: 502 }), visit: { id: 502, visit_number: 'OP000013' }, slip: SLIP, patient: null })
      }),
    )
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await choosePatient(dialog)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book and arrive' }))
    await within(dialog).findByRole('alert')
    await userEvent.click(within(dialog).getByRole('button', { name: /^Book one more patient/ }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(2))
    expect(callsTo(fetch, 'POST', '/appointments')[0]?.body).toMatchObject({ arrive: true })
    expect(callsTo(fetch, 'POST', '/appointments')[1]?.body).toMatchObject({ overbook: true, arrive: true })
    expect(await screen.findByRole('dialog', { name: 'OP slip' })).toHaveTextContent('OP000013')
  })
})

describe('Verify R13b: Close retries with the reloaded row after a stale refusal', () => {
  it('sends the version of the reloaded list with a new request id', async () => {
    let refused = false
    const list = () => ({ ...MISSED_ONE, items: [{ ...MISSED_ONE.items[0]!, version: refused ? 4 : 3 }] })
    const fetch = apptApi(
      DESK,
      at('GET', '/appointments/missed', () => json(200, list())),
      on('POST', '/appointments/501/close-missed', () => {
        if (refused) return json(200, { appointment: appt({ id: 501, status: 'missed', version: 5 }) })
        refused = true
        return failure(409, 'stale_record', 'This record was changed by someone else. Reload it.')
      }),
    )
    renderApp('/reception/appointments?tab=missed')
    await userEvent.click(await screen.findByRole('button', { name: 'Close Test Patient Four' }))
    const dialog = await screen.findByRole('dialog', { name: 'Close · Test Patient Four' })
    await userEvent.type(within(dialog).getByLabelText(/^Reason/), 'Invented reason')
    const before = missedCalls(fetch)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close without rebooking' }))
    await screen.findByText('This record was changed by someone else. Reload it.')
    await waitFor(() => expect(missedCalls(fetch)).toBeGreaterThan(before))
    await userEvent.click(within(screen.getByRole('dialog', { name: 'Close · Test Patient Four' })).getByRole('button', { name: 'Close without rebooking' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments/501/close-missed')).toHaveLength(2))
    const [first, second] = callsTo(fetch, 'POST', '/appointments/501/close-missed')
    expect(first?.body).toEqual({ reason: 'Invented reason', version: 3 })
    expect(second?.body).toEqual({ reason: 'Invented reason', version: 4 })
    expect(second?.headers['Idempotency-Key']).not.toBe(first?.headers['Idempotency-Key'])
  })
})

// F-10-T5 (PRD #62 req. 11, 12, 15): the Journey field of the booking and reschedule dialogs.
const JOURNEY_LABEL = 'Test Acne Course · Dr. Test Doctor · since 05 Nov 2026'
const ACTIVE_JOURNEYS = {
  items: [
    { id: 7, label: 'Test Acne Course', doctor: 'Dr. Test Doctor', start_date: '2026-11-05', branch_id: 11 },
    { id: 8, label: 'Test Hair Course', doctor: 'Dr. Other Doctor', start_date: '2026-12-01', branch_id: 11 },
  ],
}
const withJourneys = (...more: Route[]) => [at('GET', '/journeys/active', () => json(200, ACTIVE_JOURNEYS)), ...more]
const POSTED = on('POST', '/appointments', () => json(201, { appointment: appt({ id: 310, start: '09:15' }), visit: null, slip: null, patient: null }))
const JOURNEYS_OFF = { ...OPTIONS, journeys_enabled: false, branches: OPTIONS.branches.map((b) => ({ ...b, journeys_enabled: false })) }

describe('the Journey field of the booking dialog', () => {
  it('lists the patient active journeys once a patient is chosen, with No journey for an optional type', async () => {
    const fetch = apptApi(DESK, ...withJourneys(POSTED))
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    expect(within(dialog).queryByLabelText(/Journey/)).not.toBeInTheDocument()
    await choosePatient(dialog)
    const field = await within(dialog).findByLabelText('Journey')
    expect(within(field).getByRole('option', { name: 'No journey' })).toBeInTheDocument()
    expect(within(field).getByRole('option', { name: JOURNEY_LABEL })).toBeInTheDocument()
    expect(fetch.mock.calls.some(([u]) => String(u) === '/api/v1/journeys/active?patient_id=101&branch_id=11')).toBe(true)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments')[0]!.body).not.toHaveProperty('journey_id')
  })

  it('links the chosen journey in the booking', async () => {
    const fetch = apptApi(DESK, ...withJourneys(POSTED))
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await choosePatient(dialog)
    await userEvent.selectOptions(await within(dialog).findByLabelText('Journey'), JOURNEY_LABEL)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments')[0]!.body).toMatchObject({ patient_id: 101, journey_id: 7 })
  })

  it('requires a journey for a needs-journey type: no No journey option, and no request without one', async () => {
    const fetch = apptApi(DESK, ...withJourneys(POSTED))
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await choosePatient(dialog)
    await userEvent.selectOptions(within(dialog).getByLabelText('Type'), 'Follow-up')
    const field = await within(dialog).findByLabelText(/Journey/)
    expect(field).toHaveAttribute('aria-required', 'true')
    expect(within(field).queryByRole('option', { name: 'No journey' })).not.toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    expect(await within(dialog).findByText("Choose the patient's treatment journey for this appointment type.")).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(0)
    await userEvent.selectOptions(field, 'Test Hair Course · Dr. Other Doctor · since 01 Dec 2026')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments')[0]!.body).toMatchObject({ appointment_type_id: 8, journey_id: 8 })
  })

  it('says so when the patient has no active journey for a needs-journey type', async () => {
    apptApi(DESK)
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await choosePatient(dialog)
    await userEvent.selectOptions(within(dialog).getByLabelText('Type'), 'Follow-up')
    expect(await within(dialog).findByText(/no active treatment journey/)).toBeInTheDocument()
  })

  it('is hidden for a new patient', async () => {
    apptApi(DESK, ...withJourneys())
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await userEvent.click(within(dialog).getByRole('button', { name: 'New patient' }))
    expect(within(dialog).queryByLabelText(/Journey/)).not.toBeInTheDocument()
  })

  it('is hidden, and not asked for, while journeys are switched off at the booking branch', async () => {
    const fetch = apptApi(DESK, at('GET', '/appointments/options', () => json(200, JOURNEYS_OFF)), ...withJourneys())
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await choosePatient(dialog)
    await userEvent.selectOptions(within(dialog).getByLabelText('Type'), 'Follow-up')
    expect(within(dialog).queryByLabelText(/Journey/)).not.toBeInTheDocument()
    expect(fetch.mock.calls.some(([u]) => String(u).startsWith('/api/v1/journeys/active'))).toBe(false)
  })

  it('shows a refusal of the server under the Journey field', async () => {
    apptApi(DESK, ...withJourneys(on('POST', '/appointments', () => failure(409, 'journey_not_active', 'This journey is on hold.', 'journey_id'))))
    renderApp('/reception/appointments')
    const dialog = await openBooking()
    await choosePatient(dialog)
    await userEvent.selectOptions(await within(dialog).findByLabelText('Journey'), JOURNEY_LABEL)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(within(dialog).getByLabelText('Journey')).toHaveAccessibleDescription('This journey is on hold.'))
  })

  it('pre-fills the missed appointment journey when rebooking', async () => {
    const missed = appt({ id: 501, status: 'missed', local_date: '2026-12-16', patient_name: 'Test Patient Four', start: '10:00', patient_id: 104, appointment_type_id: 8, journey_id: 7, journey: { id: 7, label: 'Test Acne Course' } })
    const fetch = apptApi(DESK, ...withJourneys(
      at('GET', '/appointments/missed', () => json(200, { from: '2026-12-12', to: TODAY, branch_id: 11, items: [missed] })),
      POSTED,
    ))
    renderApp('/reception/appointments?tab=missed')
    await userEvent.click(await screen.findByRole('button', { name: 'Rebook Test Patient Four' }))
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    await waitFor(() => expect(within(dialog).getByLabelText(/Journey/)).toHaveValue('7'))
    setValue(within(dialog).getByLabelText('Date'), '2026-12-21')
    await within(dialog).findByRole('option', { name: '09:15' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Time'), '09:15')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments')[0]!.body).toMatchObject({ rebooked_from_id: 501, journey_id: 7 })
  })
})

describe('the Journey in the appointment dialog and the reschedule form', () => {
  const FOLLOW_UP = appt({ appointment_type_id: 8, appointment_type: 'Follow-up' })
  const LINKED = appt({ appointment_type_id: 8, appointment_type: 'Follow-up', journey_id: 7, journey: { id: 7, label: 'Test Acne Course' } })
  const detailsOf = (a: ReturnType<typeof appt>) => on('GET', '/appointments/301', () => json(200, { appointment: a, events: EVENTS }))
  const rescheduling = async () => {
    renderApp('/reception/appointments')
    const dialog = await openAppointment()
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Reschedule' }))
    await waitFor(() => expect(within(dialog).getByLabelText('Time')).toHaveValue('09:00'))
    return dialog
  }

  it('shows the journey of a linked appointment in its details, and as text when rescheduling', async () => {
    const fetch = apptApi(DESK, ...withJourneys(detailsOf(LINKED), on('POST', '/appointments/301/reschedule', () => json(200, { appointment: LINKED }))))
    const dialog = await rescheduling()
    expect(within(dialog).getByText('Test Acne Course')).toBeInTheDocument()
    expect(within(dialog).getByText(/Moving keeps the link to this journey/)).toBeInTheDocument()
    expect(within(dialog).queryByRole('combobox', { name: /Journey/ })).not.toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Move appointment' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments/301/reschedule')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments/301/reschedule')[0]!.body).not.toHaveProperty('journey_id')
  })

  it('asks for a journey when rescheduling an unlinked needs-journey appointment, and sends it', async () => {
    const fetch = apptApi(DESK, ...withJourneys(detailsOf(FOLLOW_UP), on('POST', '/appointments/301/reschedule', () => json(200, { appointment: LINKED }))))
    const dialog = await rescheduling()
    const field = await within(dialog).findByLabelText(/Journey/)
    expect(field).toHaveAttribute('aria-required', 'true')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Move appointment' }))
    expect(await within(dialog).findByText("Choose the patient's treatment journey for this appointment type.")).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/appointments/301/reschedule')).toHaveLength(0)
    await userEvent.selectOptions(field, JOURNEY_LABEL)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Move appointment' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments/301/reschedule')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments/301/reschedule')[0]!.body).toMatchObject({ journey_id: 7, version: 1 })
  })

  it('asks for no journey for an unlinked appointment of an optional type', async () => {
    apptApi(DESK, ...withJourneys())
    const dialog = await rescheduling()
    expect(within(dialog).queryByLabelText(/Journey/)).not.toBeInTheDocument()
  })

  it('asks for no journey while journeys are switched off', async () => {
    apptApi(DESK, at('GET', '/appointments/options', () => json(200, JOURNEYS_OFF)), detailsOf(FOLLOW_UP), ...withJourneys())
    const dialog = await rescheduling()
    expect(within(dialog).queryByLabelText(/Journey/)).not.toBeInTheDocument()
  })

  it('names a refusal of the server on the Journey field when rescheduling', async () => {
    apptApi(DESK, ...withJourneys(detailsOf(FOLLOW_UP), on('POST', '/appointments/301/reschedule', () => failure(422, 'journey_other_patient', 'This journey belongs to another patient.', 'journey_id'))))
    const dialog = await rescheduling()
    await userEvent.selectOptions(await within(dialog).findByLabelText(/Journey/), JOURNEY_LABEL)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Move appointment' }))
    await waitFor(() => expect(within(dialog).getByLabelText(/Journey/)).toHaveAccessibleDescription('This journey belongs to another patient.'))
  })
})

describe('Verify F1: a rebook whose missed appointment journey is no longer active', () => {
  const STALE = appt({ id: 501, status: 'missed', local_date: '2026-12-16', patient_name: 'Test Patient Four', start: '10:00', patient_id: 104, appointment_type_id: 7, journey_id: 7, journey: { id: 7, label: 'Test Acne Course' } })
  const rebook = async (active: unknown[], ...more: Route[]) => {
    const fetch = apptApi(DESK,
      at('GET', '/journeys/active', () => json(200, { items: active })),
      at('GET', '/appointments/missed', () => json(200, { from: '2026-12-12', to: TODAY, branch_id: 11, items: [STALE] })),
      ...more)
    renderApp('/reception/appointments?tab=missed')
    await userEvent.click(await screen.findByRole('button', { name: 'Rebook Test Patient Four' }))
    const dialog = await screen.findByRole('dialog', { name: 'Book appointment' })
    setValue(within(dialog).getByLabelText('Date'), '2026-12-21')
    await within(dialog).findByRole('option', { name: '09:15' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Time'), '09:15')
    return { fetch, dialog }
  }

  it('does not send the stale journey when the picker is empty', async () => {
    const { fetch, dialog } = await rebook([], POSTED)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments')[0]!.body).not.toHaveProperty('journey_id')
  })

  it('does not send the stale journey when the picker lists other journeys', async () => {
    const { fetch, dialog } = await rebook([ACTIVE_JOURNEYS.items[1]], POSTED)
    await waitFor(() => expect(within(dialog).getByLabelText('Journey')).toHaveValue(''))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/appointments')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/appointments')[0]!.body).not.toHaveProperty('journey_id')
  })

  it('shows a Journey refusal even when the field is not shown', async () => {
    const { dialog } = await rebook([], on('POST', '/appointments', () => failure(409, 'journey_not_active', 'This journey is on hold.', 'journey_id')))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Book' }))
    expect(await within(dialog).findByText('This journey is on hold.')).toBeInTheDocument()
  })
})

// F-16 (REQ-FUP-006): an appointment that was booked from a follow-up is marked, so planned follow-ups are told apart
// from other visits.
describe('the follow-up marker', () => {
  const FROM_FOLLOW_UP = appt({ follow_up_id: 12 })

  it('marks a follow-up booking on the day grid', async () => {
    apptApi(READ, at('GET', '/appointments/day', () => json(200, { ...DAY, appointments: [FROM_FOLLOW_UP] })))
    renderApp('/reception/appointments')
    const booked = await within(await grid()).findByRole('button', { name: /^Appointment 09:00, Scheduled/ })
    expect(booked).toHaveTextContent('Follow-up')
  })

  it('does not mark an ordinary booking', async () => {
    apptApi(READ)
    renderApp('/reception/appointments')
    const plain = await within(await grid()).findByRole('button', { name: /^Appointment 09:00, Scheduled/ })
    expect(plain).not.toHaveTextContent('Follow-up')
  })

  it('marks it in the appointment dialog', async () => {
    apptApi(READ, at('GET', '/appointments/day', () => json(200, { ...DAY, appointments: [FROM_FOLLOW_UP] })), on('GET', '/appointments/301', () => json(200, { appointment: FROM_FOLLOW_UP, events: EVENTS })))
    renderApp('/reception/appointments')
    await userEvent.click(await within(await grid()).findByRole('button', { name: /^Appointment 09:00, Scheduled/ }))
    const dialog = await screen.findByRole('dialog', { name: 'Test Patient One · 09:00' })
    await within(dialog).findByText('Patient asked')
    expect(within(dialog).getByText('Follow-up')).toBeInTheDocument()
  })

  it('marks it in Arrived today', async () => {
    apptApi(READ, at('GET', '/appointments/arrived', () => json(200, { date: TODAY, branch_id: 11, items: [appt({ id: 401, status: 'arrived', follow_up_id: 12, visit_number: 'OP000021', arrival_time: '09:05' })] })))
    renderApp('/reception/appointments?tab=arrived')
    const table = await screen.findByRole('table', { name: 'Arrived today · Dr. Test Doctor' })
    expect(within(table).getByText('Follow-up')).toBeInTheDocument()
  })
})
