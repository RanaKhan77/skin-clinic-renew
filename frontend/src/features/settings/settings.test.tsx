import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-03-T04 (Master PRD F-03-T05; PRD req. 11): Admin › Settings. AC1 tabs and rows, AC2 Later
// stage, permissions and the menu, AC3 branding, licence, print and number series, AC4 states and
// row types; Product Owner decision 7760574233 (c): settings set by the server installation are
// read-only. Invented data only.

const VIEW = 'admin.settings.view'
const MANAGE = 'admin.settings.manage'

const AREAS = [
  { code: 'organisation', title: 'Organisation and print', can_change: true },
  { code: 'numbering', title: 'Numbering', can_change: true },
  { code: 'security', title: 'Security', can_change: true },
  { code: 'billing', title: 'Billing and payments', can_change: false },
  { code: 'procedures', title: 'Procedures and packages', can_change: false },
]

type Entry = Record<string, unknown>
const entry = (over: Entry): Entry => ({
  key: 'x.y', area: 'security', label: 'Label', help: 'Help text.', scope: 'organisation', type: 'int',
  default: 5, minimum: null, maximum: null, choices: null, nullable: false, stage: 'built', feature: null,
  secret: false, installation_only: false, can_change: true, value: 5, source: 'default', version: null,
  updated_by: null, updated_by_name: null, updated_at: null, ...over,
})

const LOCKOUT = entry({
  key: 'security.lockout_attempts', label: 'Failed sign-ins before lock-out', help: 'Wrong passwords in a row.',
  default: 5, minimum: 3, maximum: 20, value: 6, source: 'own', version: 2, updated_by: 1,
  updated_by_name: 'Test Admin', updated_at: '2026-12-10T09:30:00Z',
})
const PASSWORD_LENGTH = entry({
  key: 'security.password_min_length', label: 'Password length', default: 8, value: 8, minimum: 8, maximum: 64,
  installation_only: true, can_change: false,
})
const CANCEL_WINDOW = entry({
  key: 'billing.cancel_window', label: 'Bill cancellation window', type: 'choice', default: 'same_day',
  value: 'same_day', choices: ['same_day'], stage: 'later', feature: 'F-11', can_change: false,
})
const SECURITY = [LOCKOUT, PASSWORD_LENGTH, CANCEL_WINDOW]

const ORGANISATION = [
  entry({
    key: 'print.paper.pharmacy_bill', area: 'organisation', label: 'Paper size: pharmacy bill', type: 'choice',
    default: 'A4', value: 'A4', choices: ['A4', 'A5'],
  }),
  entry({
    key: 'print.declaration_text', area: 'organisation', label: 'Declaration text on bills', type: 'text',
    default: null, value: null, nullable: true,
  }),
  entry({ key: 'test.opening', area: 'organisation', label: 'Opening time', type: 'time', default: '09:00', value: '09:00' }),
  entry({ key: 'locations.outside_enabled', area: 'organisation', label: 'Outside locations', type: 'bool', default: false, value: false }),
  entry({
    key: 'test.formats', area: 'organisation', label: 'Export formats', type: 'list', default: ['excel', 'pdf'],
    value: ['excel'], choices: ['excel', 'pdf'], source: 'own', version: 1,
  }),
]

const PROCEDURES = [
  entry({
    key: 'test.branch_count', area: 'procedures', label: 'Branch count', scope: 'branch', default: 10, value: 10,
  }),
]

const SERIES = [
  {
    id: 7, key: 'patient', label: 'Patient number', branch_id: 11, branch_code: 'TB1', pattern: '{branch}{number}',
    padding: 5, reset_rule: 'never', period: '', next_number: 42, preview: 'TB100042', version: 3,
  },
  {
    id: null, key: 'receipt', label: 'Receipt', branch_id: 11, branch_code: 'TB1', pattern: '{branch}/RC/{fy}/{number}',
    padding: 4, reset_rule: 'financial_year', period: '2026-27', next_number: 1, preview: 'TB1/RC/2026-27/0001', version: null,
  },
]

const ORG_BRANDING = { display_name: 'Test Clinic', logo_file_id: null, accent_colour: '#0f766e', bill_header_lines: 'Line one', version: 4 }
const BRANCH_BRANDING = { display_name: null, logo_file_id: null, accent_colour: null, bill_header_lines: null, version: 1 }
const LICENCE = { licence_holder: 'Test Holder', licence_users_allowed: 10, licence_branches_allowed: 3, support_ends_on: null, version: 2 }
const HEADER = {
  branch_id: 11, name: 'Test Clinic', logo_file_id: null, header_lines: ['Line one', 'Line two'], address: '1 Test Road',
  phone: '9000000001', email: null, gstin: '32ABCDE1234F1Z5', drug_licence_numbers: 'DL-TEST-1',
}

function signedIn(permissions: string[] = [VIEW, MANAGE, 'files.upload']): Route {
  return on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
}

function settingsApi(permissions?: string[], ...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(permissions),
    on('GET', '/auth/me', () => json(200, { ...ME, permissions: permissions ?? [VIEW, MANAGE] })),
    on('GET', '/admin/settings/areas', () => json(200, AREAS)),
    on('GET', '/admin/settings?area=security', () => json(200, SECURITY)),
    on('GET', '/admin/settings?area=organisation', () => json(200, ORGANISATION)),
    on('GET', '/admin/settings?area=numbering', () => json(200, [])),
    on('GET', '/admin/settings?area=procedures', () => json(200, PROCEDURES)),
    on('GET', '/admin/settings?area=procedures&branch_id=11', () =>
      json(200, [{ ...PROCEDURES[0], value: 20, source: 'organisation' }]),
    ),
    on('GET', '/admin/number-series', () => json(200, SERIES)),
    on('GET', '/admin/organisation/branding', () => json(200, ORG_BRANDING)),
    on('GET', '/admin/branches/11/branding', () => json(200, BRANCH_BRANDING)),
    on('GET', '/admin/organisation/licence', () => json(200, LICENCE)),
    on('GET', '/admin/print/header?branch_id=11', () => json(200, HEADER)),
  )
}

const rowOf = (label: string) => screen.getByText(label, { selector: 'b' }).closest('[data-setting-row]') as HTMLElement

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('menu and access (AC2)', () => {
  it('shows Setup › Settings with admin.settings.view', async () => {
    settingsApi()
    renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByRole('link', { name: 'Settings' })).toHaveAttribute('href', '/admin/settings')
  })

  it('hides the entry and the screen without admin.settings.view', async () => {
    fakeFetch(signedIn(['audit.view']))
    renderApp('/admin/settings')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    expect(within(nav).queryByRole('link', { name: 'Settings' })).not.toBeInTheDocument()
  })
})

describe('tabs and rows (AC1)', () => {
  it('shows the areas as tabs in the server order and opens the first one', async () => {
    settingsApi()
    renderApp('/admin/settings')
    expect(await screen.findByRole('heading', { name: 'Settings', level: 1 })).toBeInTheDocument()
    const tabs = await screen.findByRole('navigation', { name: 'Settings sections' })
    const links = within(tabs).getAllByRole('link')
    expect(links.map((l) => l.textContent)).toEqual(AREAS.map((a) => a.title))
    expect(links[0]).toHaveAttribute('aria-current', 'page')
    expect(links[2]).toHaveAttribute('href', '/admin/settings?tab=security')
    expect(await screen.findByText('Paper size: pharmacy bill')).toBeInTheDocument()
  })

  it('switches tab and loads that area', async () => {
    settingsApi()
    renderApp('/admin/settings')
    const tabs = await screen.findByRole('navigation', { name: 'Settings sections' })
    await userEvent.click(within(tabs).getByRole('link', { name: 'Security' }))
    expect(await screen.findByText('Failed sign-ins before lock-out')).toBeInTheDocument()
    expect(within(tabs).getByRole('link', { name: 'Security' })).toHaveAttribute('aria-current', 'page')
  })

  it('shows value, default and last change on each row', async () => {
    settingsApi()
    renderApp('/admin/settings?tab=security')
    await screen.findByText('Failed sign-ins before lock-out')
    const row = rowOf('Failed sign-ins before lock-out')
    expect(within(row).getByRole('spinbutton', { name: 'Failed sign-ins before lock-out' })).toHaveValue(6)
    expect(within(row).getByText(/Default: 5/)).toBeInTheDocument()
    expect(within(row).getByText(/Changed by Test Admin/)).toBeInTheDocument()
  })

  it('saves a number at once with the loaded version and shows the new last change', async () => {
    const fetch = settingsApi(undefined,
      on('PUT', '/admin/settings/security.lockout_attempts', () =>
        json(200, { ...LOCKOUT, value: 7, version: 3, updated_by_name: 'Other Admin', updated_at: '2026-12-16T08:00:00Z' }),
      ),
    )
    renderApp('/admin/settings?tab=security')
    const input = await screen.findByRole('spinbutton', { name: 'Failed sign-ins before lock-out' })
    await userEvent.clear(input)
    await userEvent.type(input, '7{Enter}')
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/settings/security.lockout_attempts')).toHaveLength(1))
    expect(callsTo(fetch, 'PUT', '/admin/settings/security.lockout_attempts')[0]!.body).toEqual({ value: 7, version: 2 })
    expect(await within(rowOf('Failed sign-ins before lock-out')).findByText(/Changed by Other Admin/)).toBeInTheDocument()
  })

  it('shows the server refusal of a value', async () => {
    settingsApi(undefined,
      on('PUT', '/admin/settings/security.lockout_attempts', () =>
        json(422, { error: { code: 'setting_invalid', message: 'The highest allowed value is 20.', field: 'value' } }),
      ),
    )
    renderApp('/admin/settings?tab=security')
    const input = await screen.findByRole('spinbutton', { name: 'Failed sign-ins before lock-out' })
    await userEvent.clear(input)
    await userEvent.type(input, '25')
    await userEvent.tab()
    expect(await screen.findByText('The highest allowed value is 20.')).toBeInTheDocument()
  })

  it('lets the same value be saved again after the server refused it (Verify R6)', async () => {
    let puts = 0
    const fetch = settingsApi(undefined,
      on('PUT', '/admin/settings/security.lockout_attempts', () => {
        puts += 1
        return puts === 1
          ? json(422, { error: { code: 'setting_invalid', message: 'Try again later.', field: 'value' } })
          : json(200, { ...LOCKOUT, value: 7, version: 3 })
      }),
    )
    renderApp('/admin/settings?tab=security')
    const input = await screen.findByRole('spinbutton', { name: 'Failed sign-ins before lock-out' })
    await userEvent.clear(input)
    await userEvent.type(input, '7{Enter}')
    expect(await screen.findByText('Try again later.')).toBeInTheDocument()
    await userEvent.type(input, '{Enter}')
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/settings/security.lockout_attempts')).toHaveLength(2))
    expect(callsTo(fetch, 'PUT', '/admin/settings/security.lockout_attempts')[1]!.body).toEqual({ value: 7, version: 2 })
  })

  it('reloads the row after a version conflict, so the next save uses the current version (Verify R6)', async () => {
    let gets = 0
    let puts = 0
    const fetch = settingsApi(undefined,
      on('GET', '/admin/settings?area=security', () => {
        gets += 1
        return json(200, gets === 1 ? SECURITY : [{ ...LOCKOUT, version: 3, updated_by_name: 'Other Admin' }, PASSWORD_LENGTH, CANCEL_WINDOW])
      }),
      on('PUT', '/admin/settings/security.lockout_attempts', () => {
        puts += 1
        return puts === 1
          ? json(409, { error: { code: 'stale_record', message: 'This record was changed by someone else.' } })
          : json(200, { ...LOCKOUT, value: 7, version: 4 })
      }),
    )
    renderApp('/admin/settings?tab=security')
    let input = await screen.findByRole('spinbutton', { name: 'Failed sign-ins before lock-out' })
    await userEvent.clear(input)
    await userEvent.type(input, '7{Enter}')
    expect(await within(rowOf('Failed sign-ins before lock-out')).findByText(/Changed by Other Admin/)).toBeInTheDocument()
    input = screen.getByRole('spinbutton', { name: 'Failed sign-ins before lock-out' })
    await userEvent.clear(input)
    await userEvent.type(input, '7{Enter}')
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/settings/security.lockout_attempts')).toHaveLength(2))
    expect(callsTo(fetch, 'PUT', '/admin/settings/security.lockout_attempts')[1]!.body).toEqual({ value: 7, version: 3 })
  })

  it('after a conflict shows the value another admin saved and says the typed value was not saved (Verify D1)', async () => {
    let gets = 0
    let puts = 0
    const fetch = settingsApi(undefined,
      on('GET', '/admin/settings?area=security', () => {
        gets += 1
        return json(200, gets === 1 ? SECURITY : [{ ...LOCKOUT, value: 9, version: 3, updated_by_name: 'Other Admin' }, PASSWORD_LENGTH, CANCEL_WINDOW])
      }),
      on('PUT', '/admin/settings/security.lockout_attempts', () => {
        puts += 1
        return puts === 1
          ? json(409, { error: { code: 'stale_record', message: 'This record was changed by someone else.' } })
          : json(200, { ...LOCKOUT, value: 7, version: 4 })
      }),
    )
    renderApp('/admin/settings?tab=security')
    const input = await screen.findByRole('spinbutton', { name: 'Failed sign-ins before lock-out' })
    await userEvent.clear(input)
    await userEvent.type(input, '7{Enter}')
    await waitFor(() =>
      expect(screen.getByRole('spinbutton', { name: 'Failed sign-ins before lock-out' })).toHaveValue(9),
    )
    const row = rowOf('Failed sign-ins before lock-out')
    expect(within(row).getByText(/Another change was saved: the value is now 9\./)).toBeInTheDocument()
    expect(within(row).getByText(/Your value 7 was not saved/)).toBeInTheDocument()

    const again = screen.getByRole('spinbutton', { name: 'Failed sign-ins before lock-out' })
    await userEvent.clear(again)
    await userEvent.type(again, '7{Enter}')
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/settings/security.lockout_attempts')).toHaveLength(2))
    expect(callsTo(fetch, 'PUT', '/admin/settings/security.lockout_attempts')[1]!.body).toEqual({ value: 7, version: 3 })
    await waitFor(() => expect(screen.queryByText(/was not saved/)).not.toBeInTheDocument())
  })

  it('keeps the conflict notice of a switch after the reload (Verify D1)', async () => {
    let gets = 0
    settingsApi(undefined,
      on('GET', '/admin/settings?area=organisation', () => {
        gets += 1
        return json(200, gets === 1 ? ORGANISATION : ORGANISATION.map((e, i) => (i === 3 ? { ...e, value: true, version: 1, source: 'own' } : e)))
      }),
      on('PUT', '/admin/settings/locations.outside_enabled', () =>
        json(409, { error: { code: 'stale_record', message: 'This record was changed by someone else.' } }),
      ),
    )
    renderApp('/admin/settings?tab=organisation')
    await userEvent.click(await screen.findByRole('switch', { name: 'Outside locations' }))
    await waitFor(() => expect(screen.getByRole('switch', { name: 'Outside locations' })).toBeChecked())
    const row = rowOf('Outside locations')
    // The other admin saved the very value this one chose (Verify O1).
    expect(within(row).getByText('Another change already saved this value.')).toBeInTheDocument()
    expect(within(row).queryByText(/was not saved/)).not.toBeInTheDocument()
  })

  it('puts an own value back to the default', async () => {
    const fetch = settingsApi(undefined,
      on('POST', '/admin/settings/security.lockout_attempts/reset', () =>
        json(200, { ...LOCKOUT, value: 5, source: 'default', version: null, updated_by_name: null, updated_at: null }),
      ),
    )
    renderApp('/admin/settings?tab=security')
    await screen.findByText('Failed sign-ins before lock-out')
    await userEvent.click(within(rowOf('Failed sign-ins before lock-out')).getByRole('button', { name: /Use the default/ }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/settings/security.lockout_attempts/reset')[0]?.body).toEqual({ version: 2 }))
    expect(await screen.findByRole('spinbutton', { name: 'Failed sign-ins before lock-out' })).toHaveValue(5)
  })
})

describe('row types (AC4)', () => {
  it('a switch, a choice, a time, a text and a list each save at once', async () => {
    const fetch = settingsApi(undefined,
      on('PUT', '/admin/settings/locations.outside_enabled', () => json(200, { ...ORGANISATION[3], value: true, version: 1, source: 'own' })),
      on('PUT', '/admin/settings/print.paper.pharmacy_bill', () => json(200, { ...ORGANISATION[0], value: 'A5', version: 1, source: 'own' })),
      on('PUT', '/admin/settings/test.opening', () => json(200, { ...ORGANISATION[2], value: '10:30', version: 1, source: 'own' })),
      on('PUT', '/admin/settings/print.declaration_text', () => json(200, { ...ORGANISATION[1], value: 'Invented text', version: 1, source: 'own' })),
      on('PUT', '/admin/settings/test.formats', () => json(200, { ...ORGANISATION[4], value: ['excel', 'pdf'], version: 2 })),
    )
    renderApp('/admin/settings?tab=organisation')
    const sw = await screen.findByRole('switch', { name: 'Outside locations' })
    expect(sw).not.toBeChecked()
    await userEvent.click(sw)
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/settings/locations.outside_enabled')[0]?.body).toEqual({ value: true, version: null }))

    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Paper size: pharmacy bill' }), 'A5')
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/settings/print.paper.pharmacy_bill')[0]?.body).toEqual({ value: 'A5', version: null }))

    const time = screen.getByLabelText('Opening time')
    await userEvent.clear(time)
    await userEvent.type(time, '10:30')
    await userEvent.tab()
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/settings/test.opening')[0]?.body).toEqual({ value: '10:30', version: null }))

    await userEvent.type(screen.getByRole('textbox', { name: 'Declaration text on bills' }), 'Invented text')
    await userEvent.tab()
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/settings/print.declaration_text')[0]?.body).toEqual({ value: 'Invented text', version: null }))

    const formats = screen.getByRole('group', { name: 'Export formats' })
    expect(within(formats).getByRole('checkbox', { name: 'Excel' })).toBeChecked()
    await userEvent.click(within(formats).getByRole('checkbox', { name: 'Pdf' }))
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/settings/test.formats')[0]?.body).toEqual({ value: ['excel', 'pdf'], version: 1 }))
  })

  it('shows the loading state, then an empty area', async () => {
    let release: () => void = () => undefined
    const gate = new Promise<void>((done) => (release = done))
    const slow: Route = (url, init) =>
      url === '/api/v1/admin/settings?area=numbering' && (init.method ?? 'GET') === 'GET'
        ? (gate.then(() => json(200, [])) as unknown as Response)
        : undefined
    settingsApi(undefined, slow)
    renderApp('/admin/settings?tab=numbering')
    expect(await screen.findByText('Loading settings…')).toBeInTheDocument()
    release()
    expect(await screen.findByText('No settings in this area')).toBeInTheDocument()
  })

  it('shows an error state with a retry', async () => {
    settingsApi(undefined, on('GET', '/admin/settings?area=security', () => json(500, { error: { code: 'boom', message: 'Server problem.' } })))
    renderApp('/admin/settings?tab=security')
    const alert = await screen.findByText('This could not be loaded')
    expect(alert.closest('[role="alert"]')).toHaveTextContent('Server problem.')
    expect(within(alert.closest('[role="alert"]') as HTMLElement).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })
})

describe('Later stage, permissions and installation settings (AC2; decision 7760574233 c)', () => {
  it('marks a Later-stage row and disables its control', async () => {
    settingsApi()
    renderApp('/admin/settings?tab=security')
    await screen.findByText('Bill cancellation window')
    const row = rowOf('Bill cancellation window')
    expect(within(row).getByText('Later stage')).toBeInTheDocument()
    expect(within(row).getByRole('combobox', { name: 'Bill cancellation window' })).toBeDisabled()
  })

  it('shows a setting set by the server installation read-only with the note', async () => {
    settingsApi()
    renderApp('/admin/settings?tab=security')
    await screen.findByText('Password length')
    const row = rowOf('Password length')
    expect(within(row).getByText('Set by the server installation')).toBeInTheDocument()
    expect(within(row).queryByRole('spinbutton')).not.toBeInTheDocument()
    expect(within(row).queryByRole('button')).not.toBeInTheDocument()
    expect(within(row).getByText('8')).toBeInTheDocument()
  })

  it('shows no control on rows the user may not change', async () => {
    settingsApi([VIEW], on('GET', '/admin/settings?area=security', () => json(200, [{ ...LOCKOUT, can_change: false }])))
    renderApp('/admin/settings?tab=security')
    await screen.findByText('Failed sign-ins before lock-out')
    const row = rowOf('Failed sign-ins before lock-out')
    expect(within(row).queryByRole('spinbutton')).not.toBeInTheDocument()
    expect(within(row).queryByRole('button')).not.toBeInTheDocument()
    expect(within(row).getByText('6')).toBeInTheDocument()
  })
})

describe('target picker', () => {
  it('sets a branch-scoped setting per branch', async () => {
    const fetch = settingsApi(undefined,
      on('PUT', '/admin/settings/test.branch_count', () => json(200, { ...PROCEDURES[0], value: 30, source: 'own', version: 1 })),
    )
    renderApp('/admin/settings?tab=procedures')
    const branch = await screen.findByRole('combobox', { name: 'Values for branch' })
    await userEvent.selectOptions(branch, '11')
    const row = await waitFor(() => {
      const r = rowOf('Branch count')
      expect(within(r).getByText(/organisation-wide value/i)).toBeInTheDocument()
      return r
    })
    const input = within(row).getByRole('spinbutton', { name: 'Branch count' })
    await userEvent.clear(input)
    await userEvent.type(input, '30{Enter}')
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/settings/test.branch_count')[0]?.body).toEqual({ value: 30, version: null, branch_id: 11 }))
  })
})

describe('reset label of a branch-scoped setting (Verify R7)', () => {
  const own = { ...PROCEDURES[0], value: 30, source: 'own', version: 1 }

  it('reads "Use the default" when the whole organisation is chosen', async () => {
    settingsApi(undefined, on('GET', '/admin/settings?area=procedures', () => json(200, [own])))
    renderApp('/admin/settings?tab=procedures')
    expect(await screen.findByRole('combobox', { name: 'Values for branch' })).toHaveValue('')
    const row = await waitFor(() => rowOf('Branch count'))
    expect(within(row).getByRole('button', { name: 'Use the default' })).toBeInTheDocument()
    expect(within(row).queryByRole('button', { name: 'Use the organisation-wide value' })).not.toBeInTheDocument()
  })

  it('reads "Use the organisation-wide value" when a branch is chosen', async () => {
    settingsApi(undefined, on('GET', '/admin/settings?area=procedures&branch_id=11', () => json(200, [own])))
    renderApp('/admin/settings?tab=procedures')
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Values for branch' }), '11')
    const row = await waitFor(() => {
      const r = rowOf('Branch count')
      expect(within(r).getByRole('spinbutton', { name: 'Branch count' })).toHaveValue(30)
      return r
    })
    expect(within(row).getByRole('button', { name: 'Use the organisation-wide value' })).toBeInTheDocument()
    expect(within(row).queryByRole('button', { name: 'Use the default' })).not.toBeInTheDocument()
  })
})

describe('Organisation and print (AC3)', () => {
  it('saves the organisation branding and a branch branding', async () => {
    const fetch = settingsApi(undefined,
      on('PUT', '/admin/organisation/branding', () => json(200, { ...ORG_BRANDING, display_name: 'Test Clinic Two', version: 5 })),
      on('PUT', '/admin/branches/11/branding', () => json(200, { ...BRANCH_BRANDING, display_name: 'Branch Name', version: 2 })),
    )
    renderApp('/admin/settings?tab=organisation')
    const form = await screen.findByRole('form', { name: 'Branding' })
    const name = await within(form).findByLabelText(/Display name/)
    await waitFor(() => expect(name).toHaveValue('Test Clinic'))
    await userEvent.clear(name)
    await userEvent.type(name, 'Test Clinic Two')
    await userEvent.click(within(form).getByRole('button', { name: 'Save branding' }))
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/organisation/branding')).toHaveLength(1))
    expect(callsTo(fetch, 'PUT', '/admin/organisation/branding')[0]!.body).toEqual({
      display_name: 'Test Clinic Two', logo_file_id: null, accent_colour: '#0f766e', bill_header_lines: 'Line one', version: 4,
    })

    await userEvent.selectOptions(within(form).getByRole('combobox', { name: 'Branding for' }), '11')
    await waitFor(() => expect(within(form).getByLabelText(/Display name/)).toHaveValue(''))
    await userEvent.type(within(form).getByLabelText(/Display name/), 'Branch Name')
    await userEvent.click(within(form).getByRole('button', { name: 'Save branding' }))
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/branches/11/branding')[0]?.body).toMatchObject({ display_name: 'Branch Name', version: 1 }))
  })

  it('uploads a logo as a logo file and keeps its id for the branding', async () => {
    const fetch = settingsApi(undefined,
      on('POST', '/files', () => json(201, { id: 55, category: 'logo', content_type: 'image/png', size_bytes: 10, original_name: 'logo.png', has_viewing_copy: false })),
      on('PUT', '/admin/organisation/branding', () => json(200, { ...ORG_BRANDING, logo_file_id: 55, version: 5 })),
    )
    renderApp('/admin/settings?tab=organisation')
    const form = await screen.findByRole('form', { name: 'Branding' })
    await waitFor(() => expect(within(form).getByLabelText(/Display name/)).toHaveValue('Test Clinic'))
    await userEvent.upload(within(form).getByLabelText(/Logo/), new File(['x'], 'logo.png', { type: 'image/png' }))
    await within(form).findByText(/Logo uploaded/)
    await userEvent.click(within(form).getByRole('button', { name: 'Save branding' }))
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/organisation/branding')[0]?.body).toMatchObject({ logo_file_id: 55 }))
  })

  it('saves the licence details', async () => {
    const fetch = settingsApi(undefined, on('PUT', '/admin/organisation/licence', () => json(200, { ...LICENCE, licence_users_allowed: 12, version: 3 })))
    renderApp('/admin/settings?tab=organisation')
    const form = await screen.findByRole('form', { name: 'Licence' })
    const users = await within(form).findByLabelText(/Users allowed/)
    await waitFor(() => expect(users).toHaveValue(10))
    await userEvent.clear(users)
    await userEvent.type(users, '12')
    await userEvent.click(within(form).getByRole('button', { name: 'Save licence' }))
    await waitFor(() =>
      expect(callsTo(fetch, 'PUT', '/admin/organisation/licence')[0]?.body).toEqual({
        licence_holder: 'Test Holder', licence_users_allowed: 12, licence_branches_allowed: 3, support_ends_on: null, version: 2,
      }),
    )
  })

  it('shows the print header preview of a branch', async () => {
    settingsApi()
    renderApp('/admin/settings?tab=organisation')
    const preview = await screen.findByRole('region', { name: 'Print header preview' })
    expect(await within(preview).findByText('Line two')).toBeInTheDocument()
    expect(within(preview).getByText(/32ABCDE1234F1Z5/)).toBeInTheDocument()
    expect(within(preview).getByText(/DL-TEST-1/)).toBeInTheDocument()
  })

  it('hides branding, licence and series editing without admin.settings.manage', async () => {
    settingsApi([VIEW])
    renderApp('/admin/settings?tab=organisation')
    await screen.findByText('Paper size: pharmacy bill')
    expect(screen.queryByRole('form', { name: 'Branding' })).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Licence' })).not.toBeInTheDocument()
  })
})

describe('Numbering (AC3)', () => {
  it('lists each series with its next number', async () => {
    settingsApi()
    renderApp('/admin/settings?tab=numbering')
    const table = await screen.findByRole('table', { name: 'Number series' })
    const row = within(table).getByText('Patient number').closest('tr') as HTMLElement
    expect(within(row).getByText('TB100042')).toBeInTheDocument()
    expect(within(row).getByText('42')).toBeInTheDocument()
  })

  it('edits a series and shows the server refusal when the next number is lowered', async () => {
    const fetch = settingsApi(undefined,
      on('PUT', '/admin/number-series', () =>
        json(422, { error: { code: 'number_cannot_be_lowered', message: 'The next number cannot be lower than 42.', field: 'next_number' } }),
      ),
    )
    renderApp('/admin/settings?tab=numbering')
    const table = await screen.findByRole('table', { name: 'Number series' })
    await userEvent.click(within(table).getByRole('button', { name: 'Edit Patient number TB1' }))
    const dialog = await screen.findByRole('dialog', { name: /Patient number/ })
    const next = within(dialog).getByLabelText(/Next number/)
    await userEvent.clear(next)
    await userEvent.type(next, '10')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(await within(dialog).findByText('The next number cannot be lower than 42.')).toBeInTheDocument()
    expect(callsTo(fetch, 'PUT', '/admin/number-series')[0]!.body).toEqual({
      branch_id: 11, key: 'patient', pattern: '{branch}{number}', padding: 5, reset_rule: 'never', next_number: 10, version: 3,
    })
  })

  it('offers no edit without admin.settings.manage', async () => {
    settingsApi([VIEW])
    renderApp('/admin/settings?tab=numbering')
    const table = await screen.findByRole('table', { name: 'Number series' })
    expect(within(table).queryByRole('button', { name: /^Edit / })).not.toBeInTheDocument()
  })
})

// F-11-T1 (tech spec #95 Open architecture decision 2): a setting whose value is a row of a master
// (type master_ref) is a select of the rows the server offers; the id is saved, the name is shown.
describe('a setting that refers to a master row (F-11)', () => {
  const OPTIONS = [
    { id: 31, label: 'Invented GST 18', offered: true },
    { id: 32, label: 'Invented GST 5', offered: true },
  ]
  const FEE_TAX = entry({
    key: 'billing.consultation_fee_tax_rate', area: 'billing', label: 'Consultation fee tax rate', type: 'master_ref',
    master: 'tax-rates', default: null, value: null, nullable: true, options: OPTIONS,
  })
  const billing = (...rows: Entry[]) => on('GET', '/admin/settings?area=billing', () => json(200, rows))

  it('offers the rows in a select and saves the chosen id', async () => {
    const fetch = settingsApi(undefined,
      billing(FEE_TAX),
      on('PUT', '/admin/settings/billing.consultation_fee_tax_rate', () => json(200, { ...FEE_TAX, value: 31, version: 1, source: 'own' })),
    )
    renderApp('/admin/settings?tab=billing')
    const select = await screen.findByRole('combobox', { name: 'Consultation fee tax rate' })
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['Not set', 'Invented GST 18', 'Invented GST 5'])
    expect(select).toHaveValue('')
    await userEvent.selectOptions(select, 'Invented GST 18')
    await waitFor(() =>
      expect(callsTo(fetch, 'PUT', '/admin/settings/billing.consultation_fee_tax_rate')[0]?.body).toEqual({ value: 31, version: null }),
    )
  })

  it('clears the value back to not set', async () => {
    const fetch = settingsApi(undefined,
      billing({ ...FEE_TAX, value: 32, source: 'own', version: 1 }),
      on('PUT', '/admin/settings/billing.consultation_fee_tax_rate', () => json(200, { ...FEE_TAX, value: null, version: 2, source: 'own' })),
    )
    renderApp('/admin/settings?tab=billing')
    const select = await screen.findByRole('combobox', { name: 'Consultation fee tax rate' })
    expect(select).toHaveValue('32')
    await userEvent.selectOptions(select, 'Not set')
    await waitFor(() =>
      expect(callsTo(fetch, 'PUT', '/admin/settings/billing.consultation_fee_tax_rate')[0]?.body).toEqual({ value: null, version: 1 }),
    )
  })

  it('keeps a stored row that is no longer offered, marked so', async () => {
    settingsApi(undefined,
      billing({ ...FEE_TAX, value: 33, source: 'own', version: 1, options: [...OPTIONS, { id: 33, label: 'Invented Old GST', offered: false }] }),
    )
    renderApp('/admin/settings?tab=billing')
    const select = await screen.findByRole('combobox', { name: 'Consultation fee tax rate' })
    expect(select).toHaveValue('33')
    expect(within(select).getByRole('option', { name: 'Invented Old GST (no longer offered)' })).toBeInTheDocument()
  })

  it('shows the name of the chosen row, not its id, when it cannot be changed', async () => {
    settingsApi(undefined, billing({ ...FEE_TAX, value: 31, source: 'own', version: 1, can_change: false }))
    renderApp('/admin/settings?tab=billing')
    await screen.findByText('Consultation fee tax rate', { selector: 'b' })
    const row = rowOf('Consultation fee tax rate')
    expect(await within(row).findByText('Invented GST 18')).toBeInTheDocument()
    expect(within(row).queryByRole('combobox')).not.toBeInTheDocument()
  })
})
