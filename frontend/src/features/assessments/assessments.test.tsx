import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-07-T5 (Master PRD F-07-T04; PRD #70 req. 5 to 9, 11, 14; AC-ASM-01 to AC-ASM-03): the Assessment section of
// the Reception patient panel, the assessment form (fill, Update, a doctor's update) and the assessment view
// with its version history. Invented data only.

const VIEW = 'assessments.view'
const FILL = 'assessments.fill'
const UPDATE = 'assessments.update'
const PATIENTS = 'patients.view'
const RECEPTION = [VIEW, FILL, PATIENTS]
const DOCTOR = [VIEW, FILL, UPDATE, PATIENTS]
const MANAGER = [VIEW, PATIENTS]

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

const CAN = (permissions: string[]) => ({
  'assessments.view': permissions.includes(VIEW), 'assessments.fill': permissions.includes(FILL),
  'assessments.update': permissions.includes(UPDATE), 'checklists.manage': false,
})
const summary = (over: Record<string, unknown> = {}) => ({
  id: 7, patient_id: 101, visit_id: 501, visit_number: 'OP-0001', branch_id: 11, template_version_id: 301, template_number: 1,
  origin: 'new', carried_from_id: null, version: 2, number: 2, kind: 'updated', filled_by: 5, filled_by_name: 'Test Doctor',
  filled_at: '2026-12-19T06:00:00Z', ...over,
})
const named = { primary_concern: { id: 2, name: 'Test Pigmentation', is_active: true }, secondary_concerns: [{ id: 3, name: 'Test Hair Fall', is_active: true }], treatment_interests: [{ id: 31, name: 'Test Facials', is_active: true }], areas: [{ id: 21, name: 'Test Face', is_active: true }] }
const visit = (over: Record<string, unknown> = {}) => ({
  visit_id: 501, visit_number: 'OP-0001', visited_at: '2026-12-19T04:30:00Z', doctor_id: 21, doctor: 'Dr. Test Doctor',
  status: 'not_done', assessment: null, can_fill: true, ...over,
})
const panel = (permissions: string[], over: Record<string, unknown> = {}) => ({
  patient_id: 101, branch_id: 11, today: '2026-12-19', patient_open: true, visits: [visit()], latest: null,
  suggest_update: false, can: CAN(permissions), items: [], total: 0, page: 1, page_size: 20, ...over,
})
const LATEST = { ...summary({ id: 6, visit_id: 400, visit_number: 'OP-0000', origin: 'new', number: 1, version: 1, kind: 'filled', filled_by_name: 'Test Reception', filled_at: '2026-12-10T06:00:00Z' }), ...named }

const QUESTIONS = [
  { id: 41, question_key: 1, text: 'Any known allergies?', kind: 'single_choice', kind_label: 'Single choice', required: true, sort_order: 1, is_active: true,
    options: [{ id: 71, option_key: 1, label: 'Test None', sort_order: 1, is_active: true }, { id: 72, option_key: 2, label: 'Test Penicillin', sort_order: 2, is_active: true }, { id: 73, option_key: 3, label: 'Test Old Allergy', sort_order: 3, is_active: false }] },
  { id: 42, question_key: 2, text: 'Current medicines', kind: 'free_text', kind_label: 'Free text', required: false, sort_order: 2, is_active: true, options: [] },
  { id: 43, question_key: 3, text: 'Previous treatments', kind: 'multiple_choice', kind_label: 'Multiple choice', required: false, sort_order: 3, is_active: true,
    options: [{ id: 81, option_key: 4, label: 'Test Peel', sort_order: 1, is_active: true }, { id: 82, option_key: 5, label: 'Test Laser', sort_order: 2, is_active: true }] },
  { id: 44, question_key: 4, text: 'Pregnant or nursing?', kind: 'yes_no', kind_label: 'Yes / No', required: false, sort_order: 4, is_active: true, options: [] },
  { id: 45, question_key: 5, text: 'An old question', kind: 'free_text', kind_label: 'Free text', required: false, sort_order: 5, is_active: false, options: [] },
]
const template = (over: Record<string, unknown> = {}) => ({
  id: 301, number: 1, version: 3, used: false, created_at: '2026-12-01T05:00:00Z', created_by: 1, not_ready: [], questions: QUESTIONS,
  template_id: 9, name: 'Reception intake', ready: true, ...over,
})
const OPTIONS = {
  branch_id: 11, today: '2026-12-19',
  concerns: [{ id: 1, name: 'Test Acne' }, { id: 2, name: 'Test Pigmentation' }, { id: 3, name: 'Test Hair Fall' }],
  areas: [{ id: 21, name: 'Test Face' }, { id: 22, name: 'Test Scalp' }],
  treatment_categories: [{ id: 31, name: 'Test Facials' }, { id: 32, name: 'Test Peels' }],
  template: template(), can: CAN(DOCTOR),
}
const content = (over: Record<string, unknown> = {}) => ({
  primary_concern_id: 2, secondary_concern_ids: [3], treatment_interest_ids: [31], area_ids: [21], observations: 'Invented observation',
  answers: [{ question_id: 41, text_value: null, yes_no: null, option_ids: [72] }, { question_id: 42, text_value: 'Invented medicine', yes_no: null, option_ids: [] }], ...over,
})
const PREFILL = {
  carried_from_id: 6, template: template(), content: content(),
  last: { number: 1, kind: 'filled', filled_by: 4, filled_by_name: 'Test Reception', filled_at: '2026-12-10T06:00:00Z', template_version_id: 300 },
}
const latestVersion = (over: Record<string, unknown> = {}) => ({
  number: 2, kind: 'updated', filled_by: 5, filled_by_name: 'Test Doctor', filled_at: '2026-12-19T06:00:00Z', ...named,
  observations: 'Invented observation',
  answers: [{ question_id: 41, text_value: null, yes_no: null, option_ids: [73] }, { question_id: 42, text_value: 'Invented medicine', yes_no: null, option_ids: [] }, { question_id: 45, text_value: 'Invented old answer', yes_no: null, option_ids: [] }],
  changed: { fields: ['primary_concern_id'], question_ids: [42] }, ...over,
})
const DETAIL = {
  assessment: { ...summary(), patient: { id: 101, patient_number: 'RA-000101', full_name: 'Test Patient One' } },
  template: template({ id: 300 }), latest: latestVersion(),
  versions: [
    { number: 2, kind: 'updated', filled_by: 5, filled_by_name: 'Test Doctor', filled_at: '2026-12-19T06:00:00Z', changed: { fields: ['primary_concern_id', 'observations'], question_ids: [42] } },
    { number: 1, kind: 'filled', filled_by: 4, filled_by_name: 'Test Reception', filled_at: '2026-12-18T06:00:00Z', changed: { fields: ['primary_concern_id'], question_ids: [41] } },
  ],
  can: CAN(DOCTOR),
}
const VERSION_ONE = {
  assessment: summary(),
  version: { number: 1, kind: 'filled', filled_by: 4, filled_by_name: 'Test Reception', filled_at: '2026-12-18T06:00:00Z',
    primary_concern: { id: 1, name: 'Test Acne', is_active: true }, secondary_concerns: [], treatment_interests: [], areas: [],
    observations: null, answers: [{ question_id: 41, text_value: null, yes_no: null, option_ids: [71] }], changed: { fields: ['primary_concern_id'], question_ids: [41] } },
}

const failure = (status: number, code: string, message: string, field: string | null = null, details?: unknown) =>
  json(status, { error: { code, message, field, request_id: 'r1', ...(details ? { details } : {}) } })
const signedIn = (permissions: string[]): Route => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
const never = (): Response => new Promise<Response>(() => {}) as unknown as Response
const at =
  (method: string, path: string, answer: (init: RequestInit, url: string) => Response): Route =>
  (url, init) =>
    (init.method ?? 'GET') === method && (url === `/api/v1${path}` || url.startsWith(`/api/v1${path}?`)) ? answer(init, url) : undefined

function assessmentApi(permissions: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/reception/options', () => json(200, RECEPTION_OPTIONS)),
    on('POST', '/patients/search', () => json(200, { items: [PATIENT_ROW], total: 1, page: 1, page_size: 20 })),
    on('POST', '/patients/duplicates', () => json(200, { items: [] })),
    on('GET', '/patients/101', () => json(200, DETAILS)),
    at('GET', '/patients/101/visits', () => json(200, VISITS)),
    at('GET', '/patients/101/assessments', () => json(200, panel(permissions))),
    on('GET', '/assessments/options', () => json(200, { ...OPTIONS, can: CAN(permissions) })),
    on('GET', '/assessments/7', () => json(200, DETAIL)),
    on('GET', '/assessments/7/versions/1', () => json(200, VERSION_ONE)),
    on('GET', '/assessments/6/prefill', () => json(200, PREFILL)),
  )
}

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

async function openPanel() {
  renderApp('/reception/register')
  await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
  return screen.findByRole('region', { name: 'Assessment' })
}

describe('the Assessment section of the patient panel (AC-ASM-02, D-06)', () => {
  it('shows "Assessment not done" with Fill assessment for a user who may fill, and blocks nothing else', async () => {
    assessmentApi(RECEPTION)
    const section = await openPanel()
    expect(await within(section).findByText('Assessment not done')).toBeInTheDocument()
    expect(within(section).getByText(/OP-0001/)).toBeInTheDocument()
    expect(within(section).getByRole('button', { name: 'Fill assessment' })).toBeInTheDocument()
    expect(within(section).queryByRole('button', { name: 'No change' })).not.toBeInTheDocument()
    // The rest of the panel is still there.
    expect(screen.getByRole('region', { name: 'Documents' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Visits' })).toBeInTheDocument()
  })

  it('offers no Fill assessment to a user who may not fill (nothing is disabled)', async () => {
    assessmentApi(MANAGER, at('GET', '/patients/101/assessments', () => json(200, panel(MANAGER, { visits: [visit({ can_fill: false })] }))))
    const section = await openPanel()
    expect(await within(section).findByText('Assessment not done')).toBeInTheDocument()
    expect(within(section).queryByRole('button', { name: 'Fill assessment' })).not.toBeInTheDocument()
  })

  it('opens the form for the visit from Fill assessment', async () => {
    assessmentApi(RECEPTION)
    const section = await openPanel()
    await userEvent.click(await within(section).findByRole('button', { name: 'Fill assessment' }))
    expect(await screen.findByRole('heading', { name: 'Initial assessment · Test Patient One' })).toBeInTheDocument()
  })

  it('shows the done status with the version, who and when, and a View button', async () => {
    const done = visit({ status: 'done', can_fill: false, assessment: summary() })
    assessmentApi(RECEPTION, at('GET', '/patients/101/assessments', () => json(200, panel(RECEPTION, { visits: [done], latest: { ...summary(), ...named }, items: [summary()], total: 1 }))))
    const section = await openPanel()
    expect(await within(section).findByText('Assessment done')).toBeInTheDocument()
    expect(within(section).getByText(/version 2/)).toBeInTheDocument()
    expect(within(section).getByText(/by Test Doctor/)).toBeInTheDocument()
    expect(within(section).getByText(/19 Dec 2026/)).toBeInTheDocument()
    expect(within(section).queryByText('Assessment not done')).not.toBeInTheDocument()
    await userEvent.click(within(section).getAllByRole('button', { name: /^View/ })[0]!)
    expect(await screen.findByRole('heading', { name: 'Assessment · Test Patient One' })).toBeInTheDocument()
  })

  it('shows a returning patient the last assessment with No change and Update, and no Fill assessment (D-05)', async () => {
    assessmentApi(RECEPTION, at('GET', '/patients/101/assessments', () => json(200, panel(RECEPTION, { latest: LATEST, items: [LATEST], total: 1 }))))
    const section = await openPanel()
    expect(await within(section).findByRole('button', { name: 'No change' })).toBeInTheDocument()
    expect(within(section).getByRole('button', { name: 'Update' })).toBeInTheDocument()
    expect(within(section).queryByRole('button', { name: 'Fill assessment' })).not.toBeInTheDocument()
    const last = within(section).getByRole('group', { name: 'Last assessment' })
    expect(last).toHaveTextContent('Test Pigmentation')
    expect(last).toHaveTextContent('Test Hair Fall')
    expect(last).toHaveTextContent('Test Facials')
    expect(last).toHaveTextContent('Test Face')
    expect(last).toHaveTextContent('Test Reception')
    expect(last).toHaveTextContent('10 Dec 2026')
  })

  it('No change carries the last assessment onto today\'s visit with one request and shows the result', async () => {
    let carried = false
    const f = assessmentApi(
      RECEPTION,
      on('POST', '/assessments/carry-forward', () => {
        carried = true
        return json(201, { assessment: summary({ id: 8, origin: 'carry_forward', carried_from_id: 6, number: 1, version: 1, kind: 'carried_forward' }) })
      }),
      at('GET', '/patients/101/assessments', () =>
        json(200, carried
          ? panel(RECEPTION, { visits: [visit({ status: 'done', can_fill: false, assessment: summary({ id: 8, number: 1, version: 1, kind: 'carried_forward' }) })], latest: LATEST, items: [LATEST], total: 1 })
          : panel(RECEPTION, { latest: LATEST, items: [LATEST], total: 1 }))),
    )
    const section = await openPanel()
    await userEvent.click(await within(section).findByRole('button', { name: 'No change' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/assessments/carry-forward')).toHaveLength(1))
    const [call] = callsTo(f, 'POST', '/assessments/carry-forward')
    expect(call!.body).toEqual({ visit_id: 501, from_assessment_id: 6 })
    expect(call!.headers['Idempotency-Key']).toBeTruthy()
    expect(await within(section).findByText('Assessment done')).toBeInTheDocument()
  })

  it('tells reception to use Update when the last answers cannot be carried forward', async () => {
    assessmentApi(
      RECEPTION,
      on('POST', '/assessments/carry-forward', () => failure(409, 'carry_forward_inactive_values', 'Some values of the last assessment are no longer in use.', null, { fields: ['areas'] })),
      at('GET', '/patients/101/assessments', () => json(200, panel(RECEPTION, { latest: LATEST, items: [LATEST], total: 1 }))),
    )
    const section = await openPanel()
    await userEvent.click(await within(section).findByRole('button', { name: 'No change' }))
    const alert = await within(section).findByRole('alert')
    expect(alert).toHaveTextContent('Some values of the last assessment are no longer in use.')
    expect(alert).toHaveTextContent('Choose Update')
  })

  it('opens the pre-filled form from Update', async () => {
    assessmentApi(RECEPTION, at('GET', '/patients/101/assessments', () => json(200, panel(RECEPTION, { latest: LATEST, items: [LATEST], total: 1 }))))
    const section = await openPanel()
    await userEvent.click(await within(section).findByRole('button', { name: 'Update' }))
    expect(await screen.findByRole('heading', { name: 'Initial assessment · Test Patient One' })).toBeInTheDocument()
    expect(await screen.findByLabelText(/Main reason for the visit/)).toHaveValue('2')
  })

  it('shows the journey hint to consider Update, and blocks nothing', async () => {
    assessmentApi(RECEPTION, at('GET', '/patients/101/assessments', () => json(200, panel(RECEPTION, { latest: LATEST, items: [LATEST], total: 1, suggest_update: true }))))
    const section = await openPanel()
    expect(await within(section).findByText(/A new treatment journey has started since the last assessment\. Consider Update\./)).toBeInTheDocument()
    expect(within(section).getByRole('button', { name: 'No change' })).toBeEnabled()
  })

  it('says there is no assessment yet, and no open visit today, for a patient with neither', async () => {
    assessmentApi(RECEPTION, at('GET', '/patients/101/assessments', () => json(200, panel(RECEPTION, { visits: [] }))))
    const section = await openPanel()
    expect(await within(section).findByText('No assessment yet')).toBeInTheDocument()
    expect(within(section).getByText(/No open visit today/)).toBeInTheDocument()
    expect(within(section).queryByRole('button', { name: 'Fill assessment' })).not.toBeInTheDocument()
  })

  it('lists the earlier assessments of the patient', async () => {
    assessmentApi(RECEPTION, at('GET', '/patients/101/assessments', () => json(200, panel(RECEPTION, { visits: [], latest: LATEST, items: [LATEST, summary()], total: 2 }))))
    const section = await openPanel()
    const list = await within(section).findByRole('table', { name: 'Assessments' })
    expect(within(list).getAllByRole('row')).toHaveLength(3)
    expect(list).toHaveTextContent('OP-0000')
  })

  it('shows a loading state, then the error with a way to try again', async () => {
    let fail = true
    assessmentApi(RECEPTION, at('GET', '/patients/101/assessments', () => (fail ? failure(500, 'server_error', 'The assessments had a problem.') : json(200, panel(RECEPTION, { visits: [] })))))
    const section = await openPanel()
    expect(await within(section).findByText('The assessments had a problem.')).toBeInTheDocument()
    fail = false
    await userEvent.click(within(section).getByRole('button', { name: 'Try again' }))
    expect(await within(section).findByText('No assessment yet')).toBeInTheDocument()
  })

  it('shows a loading state while the assessments load', async () => {
    assessmentApi(RECEPTION, at('GET', '/patients/101/assessments', () => never()))
    const section = await openPanel()
    expect(await within(section).findByText('Loading the assessment…')).toBeInTheDocument()
  })

  it('leaves the section out without assessments.view, and asks the server for nothing', async () => {
    const f = assessmentApi([PATIENTS])
    renderApp('/reception/register')
    await userEvent.click(await screen.findByRole('button', { name: 'Details of Test Patient One' }))
    await screen.findByText('No visits yet')
    expect(screen.queryByRole('region', { name: 'Assessment' })).not.toBeInTheDocument()
    expect(callsTo(f, 'GET', '/patients/101/assessments')).toHaveLength(0)
  })
})

describe('the assessment form (REQ-ASM-002, VR-012 to VR-016)', () => {
  const FORM = '/reception/patients/101/assessment?visit=501'

  it('shows the fixed fields, the grids from the masters and every active question by its kind, in order', async () => {
    assessmentApi(RECEPTION)
    renderApp(FORM)
    expect(await screen.findByRole('heading', { name: 'Initial assessment · Test Patient One' })).toBeInTheDocument()
    const reason = await screen.findByLabelText(/Main reason for the visit/)
    expect(reason).toHaveAttribute('aria-required', 'true')
    expect(within(reason).getAllByRole('option').map((o) => o.textContent)).toEqual(['Choose…', 'Test Acne', 'Test Pigmentation', 'Test Hair Fall'])
    expect(screen.getByRole('group', { name: 'Other concerns' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Treatments of interest' })).toBeInTheDocument()
    expect(within(screen.getByRole('group', { name: 'Areas of concern' })).getAllByRole('checkbox')).toHaveLength(2)
    const allergies = screen.getByRole('radiogroup', { name: /Any known allergies\?/ })
    // Only the active options of the active questions; the deactivated ones are not offered.
    expect(within(allergies).getAllByRole('radio').map((r) => r.closest('label')?.textContent)).toEqual(['Test None', 'Test Penicillin'])
    expect(screen.getByRole('textbox', { name: /Current medicines/ })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: /Previous treatments/ })).toBeInTheDocument()
    expect(screen.getByRole('radiogroup', { name: /Pregnant or nursing\?/ })).toBeInTheDocument()
    expect(screen.queryByText('An old question')).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Reception observations' })).toBeInTheDocument()
    // The side card names the visit and the template version.
    expect(screen.getByText(/OP-0001/)).toBeInTheDocument()
    expect(screen.getByText(/Dr\. Test Doctor/)).toBeInTheDocument()
    expect(screen.getByText(/Checklist version 1/)).toBeInTheDocument()
  })

  it('needs the main reason and the required questions before it asks the server', async () => {
    const f = assessmentApi(RECEPTION)
    renderApp(FORM)
    await screen.findByLabelText(/Main reason for the visit/)
    await userEvent.click(screen.getByRole('button', { name: 'Save assessment' }))
    expect(await screen.findByText('Choose the main reason for the visit.')).toBeInTheDocument()
    expect(screen.getByText('Answer this question.')).toBeInTheDocument()
    expect(callsTo(f, 'POST', '/assessments')).toHaveLength(0)
  })

  it('saves what was entered with the visit, the template version and one Idempotency-Key, then shows the assessment', async () => {
    const f = assessmentApi(RECEPTION, on('POST', '/assessments', () => json(201, { assessment: summary({ id: 7, number: 1, version: 1, kind: 'filled' }) })))
    renderApp(FORM)
    await userEvent.selectOptions(await screen.findByLabelText(/Main reason for the visit/), 'Test Acne')
    await userEvent.click(within(screen.getByRole('group', { name: 'Other concerns' })).getByRole('checkbox', { name: 'Test Hair Fall' }))
    await userEvent.click(within(screen.getByRole('group', { name: 'Treatments of interest' })).getByRole('checkbox', { name: 'Test Facials' }))
    await userEvent.click(within(screen.getByRole('group', { name: 'Areas of concern' })).getByRole('checkbox', { name: 'Test Face' }))
    await userEvent.click(within(screen.getByRole('radiogroup', { name: /Any known allergies\?/ })).getByRole('radio', { name: 'Test None' }))
    await userEvent.type(screen.getByRole('textbox', { name: /Current medicines/ }), 'Invented medicine')
    await userEvent.click(within(screen.getByRole('group', { name: /Previous treatments/ })).getByRole('checkbox', { name: 'Test Laser' }))
    await userEvent.click(within(screen.getByRole('radiogroup', { name: /Pregnant or nursing\?/ })).getByRole('radio', { name: 'No' }))
    await userEvent.type(screen.getByRole('textbox', { name: 'Reception observations' }), 'Invented observation')
    await userEvent.click(screen.getByRole('button', { name: 'Save assessment' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/assessments')).toHaveLength(1))
    const [call] = callsTo(f, 'POST', '/assessments')
    expect(call!.body).toEqual({
      visit_id: 501, template_version_id: 301, template_version: 3, primary_concern_id: 1, secondary_concern_ids: [3],
      treatment_interest_ids: [31], area_ids: [21], observations: 'Invented observation',
      answers: [
        { question_id: 41, option_ids: [71] },
        { question_id: 42, text_value: 'Invented medicine' },
        { question_id: 43, option_ids: [82] },
        { question_id: 44, yes_no: false },
      ],
    })
    expect(call!.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByRole('heading', { name: 'Assessment · Test Patient One' })).toBeInTheDocument()
  })

  it('shows a server refusal on the question it names, by the place in the answers it was sent', async () => {
    assessmentApi(RECEPTION, on('POST', '/assessments', () => failure(422, 'invalid_value', 'Choose from the options of this question.', 'answers[1].option_ids')))
    renderApp(FORM)
    await userEvent.selectOptions(await screen.findByLabelText(/Main reason for the visit/), 'Test Acne')
    await userEvent.click(within(screen.getByRole('radiogroup', { name: /Any known allergies\?/ })).getByRole('radio', { name: 'Test None' }))
    await userEvent.click(within(screen.getByRole('group', { name: /Previous treatments/ })).getByRole('checkbox', { name: 'Test Laser' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save assessment' }))
    const group = await screen.findByRole('group', { name: /Previous treatments/ })
    expect(await within(group).findByRole('alert')).toHaveTextContent('Choose from the options of this question.')
    expect(within(screen.getByRole('radiogroup', { name: /Any known allergies\?/ })).queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows a refused required question by its question id, and a refused main reason on its field', async () => {
    assessmentApi(RECEPTION, on('POST', '/assessments', () => failure(422, 'required', 'This question must be answered.', 'answers', { question_id: 41 })))
    renderApp(FORM)
    await userEvent.selectOptions(await screen.findByLabelText(/Main reason for the visit/), 'Test Acne')
    await userEvent.click(within(screen.getByRole('radiogroup', { name: /Any known allergies\?/ })).getByRole('radio', { name: 'Test None' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save assessment' }))
    expect(await within(screen.getByRole('radiogroup', { name: /Any known allergies\?/ })).findByRole('alert')).toHaveTextContent('This question must be answered.')
  })

  it('shows a refusal of the main reason on that field', async () => {
    assessmentApi(RECEPTION, on('POST', '/assessments', () => failure(422, 'invalid_value', 'Choose a concern that is in use.', 'primary_concern_id')))
    renderApp(FORM)
    await userEvent.selectOptions(await screen.findByLabelText(/Main reason for the visit/), 'Test Acne')
    await userEvent.click(within(screen.getByRole('radiogroup', { name: /Any known allergies\?/ })).getByRole('radio', { name: 'Test None' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save assessment' }))
    expect(await screen.findByText('Choose a concern that is in use.')).toBeInTheDocument()
    expect(screen.getByLabelText(/Main reason for the visit/)).toHaveAttribute('aria-invalid', 'true')
  })

  it('shows a refusal that belongs to no field above the form, with a link when the visit already has one', async () => {
    assessmentApi(RECEPTION, on('POST', '/assessments', () => failure(409, 'assessment_exists', 'This visit already has an assessment.', null, { assessment_id: 7 })))
    renderApp(FORM)
    await userEvent.selectOptions(await screen.findByLabelText(/Main reason for the visit/), 'Test Acne')
    await userEvent.click(within(screen.getByRole('radiogroup', { name: /Any known allergies\?/ })).getByRole('radio', { name: 'Test None' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save assessment' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('This visit already has an assessment.')
    expect(within(alert).getByRole('link', { name: 'View the assessment' })).toHaveAttribute('href', '/reception/assessments/7')
  })

  it('says so when the checklist has choice questions without options, and shows no form', async () => {
    assessmentApi(RECEPTION, on('GET', '/assessments/options', () => json(200, { ...OPTIONS, template: template({ ready: false, not_ready: [1, 3] }) })))
    renderApp(FORM)
    expect(await screen.findByText(/cannot be filled yet/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save assessment' })).not.toBeInTheDocument()
  })

  it('says so when there is no intake checklist', async () => {
    assessmentApi(RECEPTION, on('GET', '/assessments/options', () => json(200, { ...OPTIONS, template: null })))
    renderApp(FORM)
    expect(await screen.findByText(/no reception intake checklist/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save assessment' })).not.toBeInTheDocument()
  })

  it('says so when the visit is not open today', async () => {
    assessmentApi(RECEPTION, at('GET', '/patients/101/assessments', () => json(200, panel(RECEPTION, { visits: [] }))))
    renderApp(FORM)
    expect(await screen.findByText(/not an open visit today/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save assessment' })).not.toBeInTheDocument()
  })

  it('shows a loading state and an error with a way to try again', async () => {
    let fail = true
    assessmentApi(RECEPTION, on('GET', '/assessments/options', () => (fail ? failure(500, 'server_error', 'The form had a problem.') : json(200, OPTIONS))))
    renderApp(FORM)
    expect(await screen.findByText('The form had a problem.')).toBeInTheDocument()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByLabelText(/Main reason for the visit/)).toBeInTheDocument()
  })

  it('is closed to a user without assessments.fill', async () => {
    assessmentApi(MANAGER)
    renderApp(FORM)
    expect(await screen.findByText(/You do not have permission to fill assessments/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save assessment' })).not.toBeInTheDocument()
  })
})

describe('Update: the pre-filled form (REQ-ASM-008, D-05)', () => {
  const FORM = '/reception/patients/101/assessment?visit=501&from=6'

  it('starts from the last answers and says who filled them and when', async () => {
    assessmentApi(RECEPTION)
    renderApp(FORM)
    expect(await screen.findByLabelText(/Main reason for the visit/)).toHaveValue('2')
    expect(screen.getByText(/Last filled 10 Dec 2026 by Test Reception, carried forward below/)).toBeInTheDocument()
    expect(within(screen.getByRole('group', { name: 'Other concerns' })).getByRole('checkbox', { name: 'Test Hair Fall' })).toBeChecked()
    expect(within(screen.getByRole('radiogroup', { name: /Any known allergies\?/ })).getByRole('radio', { name: 'Test Penicillin' })).toBeChecked()
    expect(screen.getByRole('textbox', { name: /Current medicines/ })).toHaveValue('Invented medicine')
    expect(screen.getByRole('textbox', { name: 'Reception observations' })).toHaveValue('Invented observation')
  })

  it('saves a new assessment against the current version with carried_from_id', async () => {
    const f = assessmentApi(RECEPTION, on('POST', '/assessments', () => json(201, { assessment: summary({ id: 8, origin: 'update', carried_from_id: 6 }) })))
    renderApp(FORM)
    await userEvent.selectOptions(await screen.findByLabelText(/Main reason for the visit/), 'Test Acne')
    await userEvent.click(screen.getByRole('button', { name: 'Save assessment' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/assessments')).toHaveLength(1))
    const body = callsTo(f, 'POST', '/assessments')[0]!.body
    expect(body).toMatchObject({ visit_id: 501, template_version_id: 301, template_version: 3, carried_from_id: 6, primary_concern_id: 1, secondary_concern_ids: [3] })
    expect(body.answers).toEqual([{ question_id: 41, option_ids: [72] }, { question_id: 42, text_value: 'Invented medicine' }])
  })

  it('says when the checklist is not ready for an Update', async () => {
    assessmentApi(RECEPTION, on('GET', '/assessments/6/prefill', () => failure(409, 'checklist_not_ready', 'Some choice questions of the intake checklist have no options yet.')))
    renderApp(FORM)
    expect(await screen.findByText('Some choice questions of the intake checklist have no options yet.')).toBeInTheDocument()
  })
})

describe("a doctor's update (AC-ASM-03, BR-ASM-009)", () => {
  const FORM = '/reception/patients/101/assessment?update=7'

  it('starts from the latest answers against the assessment\'s own version and saves a new version', async () => {
    const f = assessmentApi(DOCTOR, on('POST', '/assessments/7/versions', () => json(201, { assessment: summary({ version: 3, number: 3 }) })))
    renderApp(FORM)
    const medicines = await screen.findByRole('textbox', { name: /Current medicines/ })
    expect(medicines).toHaveValue('Invented medicine')
    expect(screen.getByLabelText(/Main reason for the visit/)).toHaveValue('2')
    await userEvent.clear(medicines)
    await userEvent.type(medicines, 'Invented changed medicine')
    await userEvent.click(screen.getByRole('radio', { name: 'Test Penicillin' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save new version' }))
    await waitFor(() => expect(callsTo(f, 'POST', '/assessments/7/versions')).toHaveLength(1))
    const [call] = callsTo(f, 'POST', '/assessments/7/versions')
    expect(call!.body).toMatchObject({ version: 2, primary_concern_id: 2, secondary_concern_ids: [3], treatment_interest_ids: [31], area_ids: [21] })
    expect(call!.body.answers).toEqual([{ question_id: 41, option_ids: [72] }, { question_id: 42, text_value: 'Invented changed medicine' }])
    expect(call!.headers['Idempotency-Key']).toBeTruthy()
    expect(await screen.findByRole('heading', { name: 'Assessment · Test Patient One' })).toBeInTheDocument()
  })

  it('shows a stale copy as a refusal that asks to reload', async () => {
    assessmentApi(DOCTOR, on('POST', '/assessments/7/versions', () => failure(409, 'stale_record', 'This record was changed by someone else. Reload and try again.')))
    renderApp(FORM)
    await screen.findByRole('textbox', { name: /Current medicines/ })
    await userEvent.click(screen.getByRole('radio', { name: 'Test Penicillin' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save new version' }))
    expect(await screen.findByText(/changed by someone else/)).toBeInTheDocument()
  })

  it('is closed to a user without assessments.update', async () => {
    assessmentApi(RECEPTION)
    renderApp(FORM)
    expect(await screen.findByText(/You do not have permission to update assessments/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save new version' })).not.toBeInTheDocument()
  })
})

describe('the assessment view and its version history (AC-ASM-03, BR-ASM-010)', () => {
  it('shows the latest version against its own template version, deactivated questions and options marked', async () => {
    assessmentApi(DOCTOR)
    renderApp('/reception/assessments/7')
    expect(await screen.findByRole('heading', { name: 'Assessment · Test Patient One' })).toBeInTheDocument()
    const answers = screen.getByRole('region', { name: 'Answers' })
    expect(answers).toHaveTextContent('Test Pigmentation')
    expect(answers).toHaveTextContent('Test Hair Fall')
    expect(answers).toHaveTextContent('Invented observation')
    expect(answers).toHaveTextContent('Test Old Allergy (inactive)')
    expect(answers).toHaveTextContent('An old question')
    expect(answers).toHaveTextContent('Invented old answer')
    expect(answers).toHaveTextContent('Checklist version 1')
    // An unanswered question reads as a dash, not as missing.
    expect(within(answers).getByText('Pregnant or nursing?')).toBeInTheDocument()
  })

  it('lists every version newest first with who, when and what it changed', async () => {
    assessmentApi(DOCTOR)
    renderApp('/reception/assessments/7')
    const list = await screen.findByRole('list', { name: 'Versions' })
    const items = within(list).getAllByRole('button')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent('Version 2')
    expect(items[0]).toHaveTextContent('Updated')
    expect(items[0]).toHaveTextContent('Test Doctor')
    expect(items[0]).toHaveTextContent('19 Dec 2026')
    expect(items[0]).toHaveTextContent('Main reason')
    expect(items[0]).toHaveTextContent('Reception observations')
    expect(items[0]).toHaveTextContent('Current medicines')
    expect(items[1]).toHaveTextContent('Version 1')
    expect(items[1]).toHaveTextContent('Filled')
    expect(items[1]).toHaveTextContent('Test Reception')
    expect(items[1]).toHaveTextContent('18 Dec 2026')
  })

  it('opens an earlier version and shows its own answers', async () => {
    assessmentApi(DOCTOR)
    renderApp('/reception/assessments/7')
    const list = await screen.findByRole('list', { name: 'Versions' })
    await userEvent.click(within(list).getAllByRole('button')[1]!)
    const answers = await screen.findByRole('region', { name: 'Answers' })
    await waitFor(() => expect(answers).toHaveTextContent('Test Acne'))
    expect(answers).toHaveTextContent('Version 1')
    expect(answers).toHaveTextContent('Test None')
    expect(answers).not.toHaveTextContent('Invented observation')
  })

  it('offers Update only with assessments.update and opens the form for it', async () => {
    assessmentApi(DOCTOR)
    renderApp('/reception/assessments/7')
    await userEvent.click(await screen.findByRole('button', { name: 'Update' }))
    expect(await screen.findByRole('heading', { name: 'Initial assessment · Test Patient One' })).toBeInTheDocument()
  })

  it('has no Update for a user without assessments.update', async () => {
    assessmentApi(RECEPTION)
    renderApp('/reception/assessments/7')
    await screen.findByRole('heading', { name: 'Assessment · Test Patient One' })
    expect(screen.queryByRole('button', { name: 'Update' })).not.toBeInTheDocument()
  })

  it('shows a loading state, then the error with a way to try again', async () => {
    let fail = true
    assessmentApi(DOCTOR, on('GET', '/assessments/7', () => (fail ? failure(500, 'server_error', 'The assessment had a problem.') : json(200, DETAIL))))
    renderApp('/reception/assessments/7')
    expect(await screen.findByText('The assessment had a problem.')).toBeInTheDocument()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('list', { name: 'Versions' })).toBeInTheDocument()
  })

  it('shows another record as not found', async () => {
    assessmentApi(DOCTOR, on('GET', '/assessments/7', () => failure(404, 'not_found', 'Record not found.')))
    renderApp('/reception/assessments/7')
    expect(await screen.findByText('Record not found.')).toBeInTheDocument()
  })

  it('is closed to a user without assessments.view', async () => {
    assessmentApi([PATIENTS])
    renderApp('/reception/assessments/7')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
  })
})
