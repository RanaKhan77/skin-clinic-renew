import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { visibleMenu } from '../../components/layout/menu'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-04-T5 (Master PRD F-04-T07; PRD #25 req. 10): Admin › Masters and pricing. Invented data only.

const VIEW = 'masters.view'
const MANAGE = 'masters.manage'
const PHARMACY = 'masters.pharmacy.manage'

type F = Record<string, unknown>
const field = (name: string, label: string, type: string, over: F = {}): F => ({
  name, label, type, required: false, max_length: null, minimum: null, maximum: null, choices: [], ref: null,
  unique: false, in_list: true, importable: true, immutable: false, ...over,
})
const NAME = field('name', 'Name', 'text', { required: true, unique: true })
const CODE = field('code', 'Code', 'code', { unique: true })
const ORDER = field('sort_order', 'Order', 'int', { minimum: 0, maximum: 9999 })

const master = (key: string, title: string, group: string, kind: string, fields: F[], over: F = {}): F => ({
  key, title, group, kind, fields, counts: { active: 3, inactive: 1 }, may_manage: true, import_enabled: true, ...over,
})

const PAYMENT_MODES = master('payment-modes', 'Payment modes', 'Billing', 'simple', [NAME, CODE, ORDER])
const GST_RATES = master('gst-rates', 'GST rates', 'Billing', 'simple', [
  NAME, CODE, field('percent', 'Percent', 'rate', { required: true, unique: true, minimum: '0', maximum: '100' }), ORDER,
], { counts: { active: 1, inactive: 0 } })
const CORPORATE = master('corporate-discounts', 'Corporate discounts', 'Billing', 'rich', [
  NAME, field('percent', 'Discount %', 'rate', { required: true, minimum: '0', maximum: '100' }),
], { counts: { active: 1, inactive: 0 } })
const TAX_RATES = master('tax-rates', 'Tax rates', 'Billing', 'rich', [NAME], { counts: { active: 1, inactive: 0 } })
const CATEGORIES = master('treatment-categories', 'Treatment categories', 'Doctors and treatments', 'simple', [NAME, CODE, ORDER], {
  counts: { active: 1, inactive: 0 },
})
const DOCTORS = master('doctors', 'Doctors', 'Doctors and treatments', 'rich', [
  NAME,
  field('designation', 'Designation', 'text'),
  field('department_id', 'Department', 'ref', { ref: 'departments' }),
  field('consultation_fee', 'Consultation fee', 'money', { minimum: '0' }),
  field('registration_number', 'Registration number', 'text', { max_length: 60 }),
  field('qualification', 'Qualification', 'text', { in_list: false }),
  field('photo_file_id', 'Photo', 'file', { in_list: false, importable: false }),
  field('signature_file_id', 'Signature', 'file', { in_list: false, importable: false }),
  field('slot_minutes', 'Slot (minutes)', 'int', { minimum: 1, maximum: 1440 }),
], { counts: { active: 1, inactive: 0 } })
const TREATMENTS = master('treatments', 'Procedures and pricing', 'Doctors and treatments', 'rich', [
  CODE,
  NAME,
  field('description', 'Description', 'long_text', { in_list: false }),
  field('treatment_category_id', 'Category', 'ref', { ref: 'treatment-categories' }),
  field('clinical_type', 'Type', 'choice', { required: true, choices: ['medical', 'cosmetic'] }),
  field('tax_rate_id', 'Tax rate', 'ref', { ref: 'tax-rates' }),
  field('duration_minutes', 'Duration (minutes)', 'int', { minimum: 1, maximum: 1440 }),
  field('default_sessions', 'Sessions', 'int', { minimum: 1 }),
  field('payment_before_queue', 'Payment before queue', 'bool', { in_list: false }),
  field('package_validity_months', 'Package validity (months)', 'int', { minimum: 1 }),
  field('room', 'Room', 'text', { max_length: 60 }),
], { counts: { active: 1, inactive: 0 } })
const UNITS = master('units', 'Units', 'Pharmacy', 'simple', [NAME, CODE, ORDER], { counts: { active: 1, inactive: 0 } })
// A master with one field of every type, to prove the generic form renders each from metadata.
const EVERY_TYPE = master('every-type', 'Every type', 'Testing', 'rich', [
  NAME,
  field('notes', 'Notes', 'long_text'),
  field('item_code', 'Item code', 'code'),
  field('days', 'Days', 'int'),
  field('fee', 'Fee', 'money'),
  field('margin', 'Margin %', 'rate'),
  field('stock', 'Stock', 'quantity'),
  field('enabled', 'Enabled', 'bool'),
  field('starts', 'Starts', 'date'),
  field('opens', 'Opens', 'time'),
  field('kind', 'Kind', 'choice', { required: true, choices: ['medicine', 'consumable'] }),
  field('unit_id', 'Unit', 'ref', { ref: 'units' }),
  field('photo_file_id', 'Photo', 'file'),
], { counts: { active: 0, inactive: 0 } })

const CATALOGUE = [PAYMENT_MODES, GST_RATES, CORPORATE, TAX_RATES, CATEGORIES, DOCTORS, TREATMENTS, UNITS]

const row = (id: number, values: F, over: F = {}): F => {
  const usedIn = (over.used_in as { table: string; count: number }[] | undefined) ?? []
  return {
    id, version: 1, is_active: true, locked: false, system_code: null, values, used_in: usedIn,
    used: usedIn.reduce((n, u) => n + u.count, 0), ...over,
  }
}
const PAYMENT_ROWS = [
  row(1, { name: 'Cash', code: null, sort_order: null }, { locked: true, system_code: 'cash', used_in: [{ table: 'bill_payment', count: 2 }] }),
  row(2, { name: 'Card', code: 'CRD', sort_order: null }),
  row(3, { name: 'Wallet', code: null, sort_order: null }, { is_active: false }),
]
const CORPORATE_ROWS = [row(7, { name: 'Sample staff scheme', percent: '10.000' }, { used_in: [{ table: 'patient', count: 4 }] })]
const DOCTOR_VALUES = {
  name: 'Dr. Sample Person', designation: 'Consultant', department_id: 41, consultation_fee: '500.00', registration_number: 'REG-0001',
  qualification: 'MD (sample)', photo_file_id: null, signature_file_id: null, slot_minutes: 15,
}
const DOCTOR_ROWS = [row(5, DOCTOR_VALUES)]
const TREATMENT_VALUES = {
  code: 'T1', name: 'Sample peel', description: null, treatment_category_id: 61, clinical_type: 'cosmetic', tax_rate_id: 71,
  duration_minutes: 30, default_sessions: 6, payment_before_queue: null, package_validity_months: 12, room: 'Room A',
}
// The procedure's own rate rows are part of it, not a use of it: "Used in" leaves them out.
const TREATMENT_ROWS = [row(8, TREATMENT_VALUES, { used_in: [{ table: 'procedure_rate', count: 2 }] })]
const RATES = {
  items: [
    { id: 92, version: 1, amount: '4000.00', effective_from: '2099-01-01', is_active: true, may_withdraw: true },
    { id: 91, version: 1, amount: '3500.00', effective_from: '2026-01-01', is_active: true, may_withdraw: false },
  ],
  current: { id: 91, version: 1, amount: '3500.00', effective_from: '2026-01-01', is_active: true, may_withdraw: false },
}

function signedIn(permissions: string[] = [VIEW, MANAGE]): Route {
  return on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
}

/** A GET of a masters list, whatever its query string; ``seen`` collects the query strings. */
function list(key: string, body: unknown | ((params: URLSearchParams) => unknown), seen?: URLSearchParams[]): Route {
  return (url, init) => {
    const prefix = `/api/v1/admin/masters/${key}?`
    if (!url.startsWith(prefix) || (init.method ?? 'GET') !== 'GET') return undefined
    const params = new URLSearchParams(url.slice(prefix.length))
    seen?.push(params)
    const out = typeof body === 'function' ? (body as (p: URLSearchParams) => unknown)(params) : body
    return json(200, out)
  }
}
const page = (items: unknown[]) => ({ items, total: items.length })

function mastersApi(...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(),
    on('GET', '/admin/masters', () => json(200, CATALOGUE)),
    list('payment-modes', page(PAYMENT_ROWS)),
    list('gst-rates', page([row(21, { name: 'Standard slab', code: null, percent: '18.000', sort_order: null })])),
    list('corporate-discounts', page(CORPORATE_ROWS)),
    list('doctors', page(DOCTOR_ROWS)),
    list('treatments', page(TREATMENT_ROWS)),
    list('treatment-categories', page([row(61, { name: 'Skin', code: null, sort_order: null })])),
    list('tax-rates', page([row(71, { name: 'GST 18%' })])),
    list('units', page([row(81, { name: 'Tablet', code: 'TAB', sort_order: null })])),
  )
}

const card = (title: string) => screen.getByRole('table', { name: title })
const rowOf = (title: string, text: string) => within(card(title)).getByText(text).closest('tr') as HTMLElement

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('menu entry Setup › Masters & pricing', () => {
  const labels = (perms: string[]) => visibleMenu((p) => perms.includes(p), false).flatMap((g) => g.items.map((i) => i.label))

  it('is shown for masters.view or masters.pharmacy.manage and hidden without both', () => {
    expect(labels([VIEW])).toContain('Masters & pricing')
    expect(labels([PHARMACY])).toContain('Masters & pricing')
    expect(labels(['audit.view'])).not.toContain('Masters & pricing')
    const setup = visibleMenu((p) => p === VIEW, false).find((g) => g.items.some((i) => i.label === 'Masters & pricing'))
    expect(setup?.title).toBe('Setup')
  })

  it('a Pharmacist holding only masters.pharmacy.manage sees it and the pharmacy masters', async () => {
    const MEDICINES = master('medicines', 'Medicines and items', 'Pharmacy', 'rich', [field('item_code', 'Item code', 'code', { required: true }), NAME])
    fakeFetch(
      signedIn([PHARMACY]),
      on('GET', '/admin/masters', () => json(200, [MEDICINES])),
      list('medicines', page([row(31, { item_code: 'ITM-1', name: 'Sample cream' })])),
    )
    renderApp('/admin/masters')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByRole('link', { name: 'Masters & pricing' })).toHaveAttribute('href', '/admin/masters')
    expect(await screen.findByRole('heading', { name: 'Masters and pricing' })).toBeInTheDocument()
    expect(await within(await screen.findByRole('table', { name: 'Medicines and items' })).findByText('Sample cream')).toBeInTheDocument()
  })

  it('a user without either permission gets neither the entry nor the screen', async () => {
    fakeFetch(signedIn(['audit.view']))
    renderApp('/admin/masters')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    expect(within(nav).queryByRole('link', { name: 'Masters & pricing' })).not.toBeInTheDocument()
  })
})

describe('Masters page: picker and simple lists', () => {
  it('shows a loading state, then the master list with counts, the picker and the chosen list', async () => {
    let release: () => void = () => undefined
    const gate = new Promise<void>((done) => (release = done))
    mastersApi((url, init) =>
      url === '/api/v1/admin/masters' && (init.method ?? 'GET') === 'GET' ? (gate.then(() => json(200, CATALOGUE)) as unknown as Response) : undefined,
    )
    renderApp('/admin/masters?m=payment-modes')
    expect(await screen.findByText('Loading masters…')).toBeInTheDocument()
    release()
    const nav = await screen.findByRole('navigation', { name: 'Masters' })
    expect(within(nav).getByRole('link', { name: /Payment modes\s*3/ })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: /Corporate discounts\s*1/ })).toHaveAttribute('href', '/admin/masters?m=corporate-discounts')
    expect(within(nav).getByText('Billing')).toBeInTheDocument()
    const picker = screen.getByRole('combobox', { name: 'Master list' })
    expect(picker).toHaveValue('payment-modes')
    expect(within(picker).getByRole('option', { name: 'Payment modes (3)' })).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'Payment modes' })).toBeInTheDocument()
    expect(await within(card('Payment modes')).findByText('Card')).toBeInTheDocument()
  })

  it('opens Procedures and pricing when no master is named', async () => {
    mastersApi(on('GET', '/admin/masters/treatments/8/rates', () => json(200, RATES)))
    renderApp('/admin/masters')
    expect(await screen.findByRole('heading', { name: 'Procedures and pricing' })).toBeInTheDocument()
  })

  it('marks the locked value without actions and shows "Used in"', async () => {
    mastersApi()
    renderApp('/admin/masters?m=payment-modes')
    await within(await screen.findByRole('table', { name: 'Payment modes' })).findByText('Card')
    const cash = rowOf('Payment modes', 'Cash')
    expect(within(cash).getByText('(locked: the system needs it)')).toBeInTheDocument()
    expect(within(cash).queryAllByRole('button')).toHaveLength(0)
    expect(within(cash).getByText('2 records')).toBeInTheDocument()
    const cardRow = rowOf('Payment modes', 'Card')
    expect(within(cardRow).getByText('Not used')).toBeInTheDocument()
    expect(within(cardRow).getByText('Active')).toBeInTheDocument()
    expect(within(cardRow).getByRole('button', { name: 'Rename Card' })).toBeInTheDocument()
    expect(within(cardRow).getByRole('button', { name: 'Deactivate Card' })).toBeInTheDocument()
    expect(within(rowOf('Payment modes', 'Wallet')).getByText('Inactive')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Delete/ })).not.toBeInTheDocument()
  })

  it('searches and filters by status on the server, with the counts on the chips', async () => {
    const seen: URLSearchParams[] = []
    mastersApi(list('payment-modes', page(PAYMENT_ROWS), seen))
    renderApp('/admin/masters?m=payment-modes')
    await within(await screen.findByRole('table', { name: 'Payment modes' })).findByText('Card')
    const filters = screen.getByRole('group', { name: 'Filter' })
    expect(within(filters).getByRole('button', { name: /All 4/ })).toHaveAttribute('aria-pressed', 'true')
    expect(within(filters).getByRole('button', { name: /Active 3/ })).toBeInTheDocument()
    await userEvent.click(within(filters).getByRole('button', { name: /Inactive 1/ }))
    await waitFor(() => expect(seen.some((p) => p.get('status') === 'inactive')).toBe(true))
    expect(within(filters).getByRole('button', { name: /Inactive 1/ })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search payment modes' }), 'ca')
    await waitFor(() => expect(seen.some((p) => p.get('q') === 'ca' && p.get('status') === 'inactive')).toBe(true))
  })

  it('adds a value inline with a request id', async () => {
    const fetch = mastersApi(on('POST', '/admin/masters/payment-modes', () => json(201, row(4, { name: 'Voucher', code: null, sort_order: null }))))
    renderApp('/admin/masters?m=payment-modes')
    await within(await screen.findByRole('table', { name: 'Payment modes' })).findByText('Card')
    const form = screen.getByRole('form', { name: 'Add a value' })
    await userEvent.click(within(form).getByRole('button', { name: 'Add' }))
    expect(await within(form).findByText('Enter the value')).toBeInTheDocument()
    await userEvent.type(within(form).getByRole('textbox', { name: 'New value' }), 'Voucher')
    await userEvent.click(within(form).getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/masters/payment-modes')).toHaveLength(1))
    const [call] = callsTo(fetch, 'POST', '/admin/masters/payment-modes')
    expect(call!.body).toEqual({ name: 'Voucher' })
    expect(call!.headers['Idempotency-Key']).toBeTruthy()
    await waitFor(() => expect(within(form).getByRole('textbox', { name: 'New value' })).toHaveValue(''))
  })

  it('asks for the required extra fields of a simple list when adding inline', async () => {
    const fetch = mastersApi(on('POST', '/admin/masters/gst-rates', () => json(201, row(22, { name: '5%', code: null, percent: '5.000', sort_order: null }))))
    renderApp('/admin/masters?m=gst-rates')
    await within(await screen.findByRole('table', { name: 'GST rates' })).findByText('Standard slab')
    const form = screen.getByRole('form', { name: 'Add a value' })
    await userEvent.type(within(form).getByRole('textbox', { name: 'New value' }), '5%')
    await userEvent.type(within(form).getByRole('textbox', { name: 'Percent' }), '5')
    await userEvent.click(within(form).getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/masters/gst-rates')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/admin/masters/gst-rates')[0]!.body).toEqual({ name: '5%', percent: '5' })
  })

  it('shows a server error of the inline add on its field', async () => {
    mastersApi(
      on('POST', '/admin/masters/payment-modes', () =>
        json(409, { error: { code: 'duplicate_value', message: 'This value is already in use.', field: 'name' } }),
      ),
    )
    renderApp('/admin/masters?m=payment-modes')
    await within(await screen.findByRole('table', { name: 'Payment modes' })).findByText('Card')
    const form = screen.getByRole('form', { name: 'Add a value' })
    await userEvent.type(within(form).getByRole('textbox', { name: 'New value' }), 'card')
    await userEvent.click(within(form).getByRole('button', { name: 'Add' }))
    expect(await within(form).findByText('This value is already in use.')).toBeInTheDocument()
  })

  it('renames a value with the version it loaded', async () => {
    const fetch = mastersApi(on('PATCH', '/admin/masters/payment-modes/2', () => json(200, row(2, { name: 'Debit card', code: 'CRD', sort_order: null }, { version: 2 }))))
    renderApp('/admin/masters?m=payment-modes')
    await within(await screen.findByRole('table', { name: 'Payment modes' })).findByText('Card')
    await userEvent.click(screen.getByRole('button', { name: 'Rename Card' }))
    const dialog = await screen.findByRole('dialog', { name: 'Rename · Card' })
    const name = within(dialog).getByRole('textbox', { name: /Name/ })
    expect(name).toHaveFocus()
    await userEvent.clear(name)
    await userEvent.type(name, 'Debit card')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(callsTo(fetch, 'PATCH', '/admin/masters/payment-modes/2')[0]!.body).toEqual({ name: 'Debit card', version: 1 })
  })

  it('deactivates and reactivates a value', async () => {
    const fetch = mastersApi(
      on('POST', '/admin/masters/payment-modes/2/deactivate', () => json(200, row(2, { name: 'Card' }, { is_active: false, version: 2 }))),
      on('POST', '/admin/masters/payment-modes/3/reactivate', () => json(200, row(3, { name: 'Wallet' }, { version: 2 }))),
    )
    renderApp('/admin/masters?m=payment-modes')
    await within(await screen.findByRole('table', { name: 'Payment modes' })).findByText('Card')
    await userEvent.click(screen.getByRole('button', { name: 'Deactivate Card' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/masters/payment-modes/2/deactivate')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/admin/masters/payment-modes/2/deactivate')[0]!.body).toEqual({ version: 1 })
    await userEvent.click(screen.getByRole('button', { name: 'Activate Wallet' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/masters/payment-modes/3/reactivate')).toHaveLength(1))
  })

  it('shows an empty state, and "Nothing matches" after a search', async () => {
    mastersApi(list('payment-modes', (p: URLSearchParams) => (p.get('q') ? page([]) : page([]))))
    renderApp('/admin/masters?m=payment-modes')
    expect(await screen.findByText('No values yet')).toBeInTheDocument()
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search payment modes' }), 'zz')
    expect(await screen.findByText('Nothing matches')).toBeInTheDocument()
  })

  it('shows an error state with a retry when the list fails, and when the catalogue fails', async () => {
    mastersApi((url) => (url.startsWith('/api/v1/admin/masters/payment-modes?') ? json(500, { error: { code: 'boom', message: 'Server problem.' } }) : undefined))
    renderApp('/admin/masters?m=payment-modes')
    const alert = (await screen.findByText('This could not be loaded')).closest('[role="alert"]') as HTMLElement
    expect(alert).toHaveTextContent('Server problem.')
    expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('shows an error state when the catalogue cannot be read', async () => {
    mastersApi(on('GET', '/admin/masters', () => json(500, { error: { code: 'boom', message: 'Catalogue problem.' } })))
    renderApp('/admin/masters')
    const alert = (await screen.findByText('This could not be loaded')).closest('[role="alert"]') as HTMLElement
    expect(alert).toHaveTextContent('Catalogue problem.')
  })

  it('hides every change action from a user who may only view', async () => {
    const readOnly = CATALOGUE.map((m) => ({ ...m, may_manage: false }))
    mastersApi(on('GET', '/admin/masters', () => json(200, readOnly)))
    renderApp('/admin/masters?m=payment-modes')
    await within(await screen.findByRole('table', { name: 'Payment modes' })).findByText('Card')
    expect(screen.queryByRole('form', { name: 'Add a value' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Rename |^Deactivate |^Activate / })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Import' })).not.toBeInTheDocument()
  })

  it('the picker and the master list are keyboard reachable links and a labelled select', async () => {
    mastersApi()
    renderApp('/admin/masters?m=payment-modes')
    const nav = await screen.findByRole('navigation', { name: 'Masters' })
    const link = within(nav).getByRole('link', { name: /GST rates/ })
    link.focus()
    expect(link).toHaveFocus()
    await userEvent.keyboard('{Enter}')
    expect(await screen.findByRole('heading', { name: 'GST rates' })).toBeInTheDocument()
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Master list' }), 'payment-modes')
    expect(await screen.findByRole('heading', { name: 'Payment modes' })).toBeInTheDocument()
  })
})

describe('rich masters: list and the generic form', () => {
  it('lists corporate discounts and edits one, deactivating it from the form', async () => {
    const fetch = mastersApi(
      on('GET', '/admin/masters/corporate-discounts/7', () => json(200, { ...CORPORATE_ROWS[0], refs: {} })),
      on('PATCH', '/admin/masters/corporate-discounts/7', () => json(200, row(7, { name: 'Sample staff scheme', percent: '12.000' }, { version: 2 }))),
      on('POST', '/admin/masters/corporate-discounts/7/deactivate', () =>
        json(200, row(7, { name: 'Sample staff scheme', percent: '12.000' }, { version: 3, is_active: false })),
      ),
    )
    renderApp('/admin/masters?m=corporate-discounts')
    const table = await screen.findByRole('table', { name: 'Corporate discounts' })
    const scheme = (await within(table).findByText('Sample staff scheme')).closest('tr') as HTMLElement
    expect(within(scheme).getByText('10%')).toBeInTheDocument()
    expect(within(scheme).getByText('4 records')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add scheme' })).toBeInTheDocument()
    await userEvent.click(within(scheme).getByRole('button', { name: 'Edit Sample staff scheme' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit scheme · Sample staff scheme' })
    const percent = await within(dialog).findByRole('textbox', { name: /Discount %/ })
    await userEvent.clear(percent)
    await userEvent.type(percent, '12')
    await userEvent.click(within(dialog).getByRole('checkbox', { name: /Active/ }))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(callsTo(fetch, 'PATCH', '/admin/masters/corporate-discounts/7')[0]!.body).toEqual({ percent: '12', version: 1 })
    expect(callsTo(fetch, 'POST', '/admin/masters/corporate-discounts/7/deactivate')[0]!.body).toEqual({ version: 2 })
  })

  it('says truthfully when the changes were saved but the deactivation failed, and keeps the form in step', async () => {
    let reads = 0
    const saved = row(7, { name: 'Sample staff scheme', percent: '12.000' }, { version: 2 })
    const fetch = mastersApi(
      on('GET', '/admin/masters/corporate-discounts/7', () => {
        reads += 1
        return json(200, { ...(reads === 1 ? CORPORATE_ROWS[0] : saved), refs: {} })
      }),
      on('PATCH', '/admin/masters/corporate-discounts/7', () => json(200, saved)),
      on('POST', '/admin/masters/corporate-discounts/7/deactivate', () =>
        json(409, { error: { code: 'invented_refusal', message: 'An invented rule keeps it active.', field: null, request_id: 'r1' } }),
      ),
    )
    renderApp('/admin/masters?m=corporate-discounts')
    const table = await screen.findByRole('table', { name: 'Corporate discounts' })
    const scheme = (await within(table).findByText('Sample staff scheme')).closest('tr') as HTMLElement
    await userEvent.click(within(scheme).getByRole('button', { name: 'Edit Sample staff scheme' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit scheme · Sample staff scheme' })
    const percent = await within(dialog).findByRole('textbox', { name: /Discount %/ })
    await userEvent.clear(percent)
    await userEvent.type(percent, '12')
    await userEvent.click(within(dialog).getByRole('checkbox', { name: /Active/ }))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(
      await within(dialog).findByText('Your changes were saved, but the record could not be deactivated: An invented rule keeps it active.'),
    ).toBeInTheDocument()
    // The form now shows what the server holds: the new percent, still active.
    expect(within(dialog).getByRole('textbox', { name: /Discount %/ })).toHaveValue('12')
    expect(within(dialog).getByRole('checkbox', { name: /Active/ })).toBeChecked()
    expect(reads).toBeGreaterThanOrEqual(2) // the form reloads the record (the list cache refreshes too)
    // A second try sends no field change again and deactivates with the saved version.
    await userEvent.click(within(dialog).getByRole('checkbox', { name: /Active/ }))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/masters/corporate-discounts/7/deactivate')).toHaveLength(2))
    expect(callsTo(fetch, 'PATCH', '/admin/masters/corporate-discounts/7')).toHaveLength(1)
    expect(callsTo(fetch, 'POST', '/admin/masters/corporate-discounts/7/deactivate')[1]!.body).toEqual({ version: 2 })
  })

  it('renders every field type from metadata and creates a record with typed values', async () => {
    const fetch = mastersApi(
      on('GET', '/admin/masters', () => json(200, [EVERY_TYPE, UNITS])),
      list('every-type', page([])),
      on('POST', '/admin/masters/every-type', () => json(201, row(99, { name: 'Sample' }))),
    )
    renderApp('/admin/masters?m=every-type')
    expect(await screen.findByText('No entries yet')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Add entry' }))
    const dialog = await screen.findByRole('dialog', { name: 'New entry · Every type' })
    const d = within(dialog)
    await userEvent.type(d.getByRole('textbox', { name: /^Name/ }), 'Sample')
    expect(d.getByRole('textbox', { name: 'Notes' }).tagName).toBe('TEXTAREA')
    await userEvent.type(d.getByRole('textbox', { name: 'Item code' }), 'IC-1')
    await userEvent.type(d.getByRole('textbox', { name: 'Days' }), '7')
    await userEvent.type(d.getByRole('textbox', { name: 'Fee' }), '250.50')
    await userEvent.type(d.getByRole('textbox', { name: 'Margin %' }), '12.5')
    await userEvent.type(d.getByRole('textbox', { name: 'Stock' }), '1.250')
    await userEvent.click(d.getByRole('checkbox', { name: 'Enabled' }))
    const starts = d.getByLabelText('Starts')
    expect(starts).toHaveAttribute('type', 'date')
    await userEvent.type(starts, '2027-02-01')
    const opens = d.getByLabelText('Opens')
    expect(opens).toHaveAttribute('type', 'time')
    await userEvent.type(opens, '09:30')
    const kind = d.getByRole('combobox', { name: /Kind/ })
    await userEvent.selectOptions(kind, 'consumable')
    const unit = d.getByRole('combobox', { name: 'Unit' })
    expect(await within(unit).findByRole('option', { name: 'Tablet' })).toBeInTheDocument()
    await userEvent.selectOptions(unit, '81')
    expect(d.getByLabelText('Photo')).toHaveAttribute('type', 'file')
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/masters/every-type')).toHaveLength(1))
    const [call] = callsTo(fetch, 'POST', '/admin/masters/every-type')
    expect(call!.body).toEqual({
      name: 'Sample', item_code: 'IC-1', days: 7, fee: '250.50', margin: '12.5', stock: '1.250', enabled: true,
      starts: '2027-02-01', opens: '09:30', kind: 'consumable', unit_id: 81,
    })
    expect(call!.headers['Idempotency-Key']).toBeTruthy()
  })

  it('checks the required fields before sending and shows a server error on its field', async () => {
    const fetch = mastersApi(
      on('POST', '/admin/masters/corporate-discounts', () =>
        json(422, { error: { code: 'out_of_range', message: 'Enter at most 100.', field: 'percent' } }),
      ),
    )
    renderApp('/admin/masters?m=corporate-discounts')
    await within(await screen.findByRole('table', { name: 'Corporate discounts' })).findByText('Sample staff scheme')
    await userEvent.click(screen.getByRole('button', { name: 'Add scheme' }))
    const dialog = await screen.findByRole('dialog', { name: 'New scheme' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(await within(dialog).findAllByText('This is required')).toHaveLength(2)
    expect(callsTo(fetch, 'POST', '/admin/masters/corporate-discounts')).toHaveLength(0)
    await userEvent.type(within(dialog).getByRole('textbox', { name: /Name/ }), 'New scheme')
    await userEvent.type(within(dialog).getByRole('textbox', { name: /Discount %/ }), '120')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(await within(dialog).findByText('Enter at most 100.')).toBeInTheDocument()
  })
})

describe('doctor form', () => {
  const doctorApi = (...more: Route[]) =>
    mastersApi(
      ...more,
      on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions: [VIEW, MANAGE, 'admin.users.view'] }))),
      on('GET', '/admin/masters/doctors/5', () =>
        json(200, { ...DOCTOR_ROWS[0], refs: { department_id: { id: 41, name: 'Sample department', is_active: true } } }),
      ),
      on('GET', '/admin/masters/doctors/5/branches', () => json(200, { version: 1, branch_ids: [11] })),
      on('GET', '/admin/masters/doctors/5/user', () => json(200, { version: 1, user: null, has_hidden_user: false })),
      on('GET', '/admin/masters/doctors/5/schedule?branch_id=11', () =>
        json(200, {
          version: 1, branch_id: 11,
          rows: [{ id: 1, weekday: 0, start_time: '10:00:00', end_time: '13:00:00', slot_minutes: 15, break_start: null, break_end: null, valid_from: null, valid_to: null }],
        }),
      ),
      on('GET', '/admin/users', () =>
        json(200, [{ id: 3, username: 'doc.user', full_name: 'Sample Doctor User', is_active: true, role_ids: [], branch_ids: [11] }]),
      ),
    )

  it('lists doctors with department, registration, fee, slot and where they consult', async () => {
    doctorApi()
    renderApp('/admin/masters?m=doctors')
    const table = await screen.findByRole('table', { name: 'Doctors' })
    const doc = (await within(table).findByText('Dr. Sample Person')).closest('tr') as HTMLElement
    expect(within(doc).getByText('REG-0001')).toBeInTheDocument()
    expect(within(doc).getByText(/500\.00/)).toBeInTheDocument()
    expect(within(doc).getByText('15 min')).toBeInTheDocument()
    expect(await within(doc).findByText('TB1')).toBeInTheDocument()
  })

  it('closes without the discard question after a save made inside the panel', async () => {
    doctorApi(on('PUT', '/admin/masters/doctors/5/branches', () => json(200, { version: 2, branch_ids: [11, 12] })))
    renderApp('/admin/masters?m=doctors')
    const table = await screen.findByRole('table', { name: 'Doctors' })
    await userEvent.click(await within(table).findByRole('button', { name: 'Edit Dr. Sample Person' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit doctor · Dr. Sample Person' })
    const d = within(dialog)
    const branches = await d.findByRole('group', { name: 'Consults at' })
    await userEvent.click(within(branches).getByRole('checkbox', { name: 'TB2 · Test Branch Two' }))
    await userEvent.click(d.getByRole('button', { name: 'Save branches' }))
    await d.findByText('Branches saved.')
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Discard the changes?' })).not.toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: 'Edit doctor · Dr. Sample Person' })).not.toBeInTheDocument()
  })

  it('keeps asking after an inline save when the main doctor fields hold unsaved typing', async () => {
    doctorApi(on('PUT', '/admin/masters/doctors/5/branches', () => json(200, { version: 2, branch_ids: [11, 12] })))
    renderApp('/admin/masters?m=doctors')
    const table = await screen.findByRole('table', { name: 'Doctors' })
    await userEvent.click(await within(table).findByRole('button', { name: 'Edit Dr. Sample Person' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit doctor · Dr. Sample Person' })
    const d = within(dialog)
    // One character only: several leave queued state updates in the test that hide the reset this test guards.
    await userEvent.type(await d.findByRole('textbox', { name: /^Name/ }), 'X')
    const branches = await d.findByRole('group', { name: 'Consults at' })
    await userEvent.click(within(branches).getByRole('checkbox', { name: 'TB2 · Test Branch Two' }))
    await userEvent.click(d.getByRole('button', { name: 'Save branches' }))
    await d.findByText('Branches saved.')
    await userEvent.keyboard('{Escape}')
    expect(screen.getByRole('dialog', { name: 'Discard the changes?' })).toBeInTheDocument()
  })

  it('saves branches, weekly timings and the linked user with the moving version', async () => {
    const fetch = doctorApi(
      on('PUT', '/admin/masters/doctors/5/branches', () => json(200, { version: 2, branch_ids: [11, 12] })),
      on('PUT', '/admin/masters/doctors/5/schedule?branch_id=11', () => json(200, { version: 3, branch_id: 11, rows: [] })),
      on('PUT', '/admin/masters/doctors/5/user', () =>
        json(200, { version: 4, user: { id: 3, username: 'doc.user', full_name: 'Sample Doctor User' }, has_hidden_user: false }),
      ),
    )
    renderApp('/admin/masters?m=doctors')
    const table = await screen.findByRole('table', { name: 'Doctors' })
    await userEvent.click(await within(table).findByRole('button', { name: 'Edit Dr. Sample Person' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit doctor · Dr. Sample Person' })
    const d = within(dialog)
    expect(await d.findByRole('option', { name: 'Sample department' })).toBeInTheDocument()

    const branches = await d.findByRole('group', { name: 'Consults at' })
    expect(within(branches).getByRole('checkbox', { name: 'TB1 · Test Branch One' })).toBeChecked()
    await userEvent.click(within(branches).getByRole('checkbox', { name: 'TB2 · Test Branch Two' }))
    await userEvent.click(d.getByRole('button', { name: 'Save branches' }))
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/masters/doctors/5/branches')).toHaveLength(1))
    expect(callsTo(fetch, 'PUT', '/admin/masters/doctors/5/branches')[0]!.body).toEqual({ branch_ids: [11, 12], version: 1 })

    const timings = d.getByRole('table', { name: 'Weekly timings' })
    expect(await within(timings).findByDisplayValue('10:00')).toBeInTheDocument()
    await userEvent.click(d.getByRole('button', { name: 'Add a timing' }))
    await userEvent.selectOptions(d.getByRole('combobox', { name: 'Day, row 2' }), '2')
    await userEvent.type(d.getByLabelText('Start, row 2'), '16:00')
    await userEvent.type(d.getByLabelText('End, row 2'), '19:00')
    await userEvent.click(d.getByRole('button', { name: 'Save timings' }))
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/masters/doctors/5/schedule?branch_id=11')).toHaveLength(1))
    const sent = callsTo(fetch, 'PUT', '/admin/masters/doctors/5/schedule?branch_id=11')[0]!.body
    expect(sent.version).toBe(2)
    expect(sent.rows).toEqual([
      { weekday: 0, start_time: '10:00', end_time: '13:00', slot_minutes: 15, break_start: null, break_end: null, valid_from: null, valid_to: null },
      { weekday: 2, start_time: '16:00', end_time: '19:00', slot_minutes: null, break_start: null, break_end: null, valid_from: null, valid_to: null },
    ])

    const userSelect = d.getByRole('combobox', { name: 'Linked user' })
    expect(await within(userSelect).findByRole('option', { name: 'Sample Doctor User (doc.user)' })).toBeInTheDocument()
    await userEvent.selectOptions(userSelect, '3')
    await userEvent.click(d.getByRole('button', { name: 'Save user link' }))
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/masters/doctors/5/user')).toHaveLength(1))
    expect(callsTo(fetch, 'PUT', '/admin/masters/doctors/5/user')[0]!.body).toEqual({ user_id: 3, version: 3 })
  })

  it('shows a schedule error from the server', async () => {
    doctorApi(
      on('PUT', '/admin/masters/doctors/5/schedule?branch_id=11', () =>
        json(422, { error: { code: 'schedule_overlap', message: 'Two timings on the same day overlap.', field: 'rows[1]' } }),
      ),
    )
    renderApp('/admin/masters?m=doctors')
    await userEvent.click(await within(await screen.findByRole('table', { name: 'Doctors' })).findByRole('button', { name: 'Edit Dr. Sample Person' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit doctor · Dr. Sample Person' })
    await within(dialog).findByDisplayValue('10:00')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save timings' }))
    expect(await within(dialog).findByText('Two timings on the same day overlap.')).toBeInTheDocument()
  })
})

describe('treatment form', () => {
  const treatmentApi = (...more: Route[]) =>
    mastersApi(
      ...more,
      on('GET', '/admin/masters/treatments/8', () =>
        json(200, {
          ...TREATMENT_ROWS[0],
          refs: { treatment_category_id: { id: 61, name: 'Skin', is_active: true }, tax_rate_id: { id: 71, name: 'GST 18%', is_active: true } },
        }),
      ),
      on('GET', '/admin/masters/treatments/8/rates', () => json(200, RATES)),
      on('GET', '/admin/masters/treatments/8/requirements', () =>
        json(200, { version: 1, items: [{ id: 1, label: 'Skin type', detail_type: 'choice', required: true, sort_order: 1 }] }),
      ),
    )

  it('lists procedures with category, rate, tax, duration, sessions, room, payment and use', async () => {
    treatmentApi()
    renderApp('/admin/masters?m=treatments')
    const table = await screen.findByRole('table', { name: 'Procedures and pricing' })
    const peel = (await within(table).findByText('Sample peel')).closest('tr') as HTMLElement
    expect(await within(peel).findByText(/3,500\.00/)).toBeInTheDocument()
    expect(await within(peel).findByText('Skin')).toBeInTheDocument()
    expect(within(peel).getByText('GST 18%')).toBeInTheDocument()
    expect(within(peel).getByText('30 min')).toBeInTheDocument()
    expect(within(peel).getByText('6 sessions')).toBeInTheDocument()
    expect(within(peel).getByText('Room A')).toBeInTheDocument()
    expect(within(peel).getByText('As the setting')).toBeInTheDocument()
    expect(within(peel).getByText('package valid 12 months')).toBeInTheDocument()
    expect(within(peel).getByText('not used yet')).toBeInTheDocument()
  })

  it('shows the rate history, adds a dated rate, withdraws a planned one and saves required details', async () => {
    const fetch = treatmentApi(
      on('POST', '/admin/masters/treatments/8/rates', () =>
        json(201, { id: 93, version: 1, amount: '4200.00', effective_from: '2099-06-01', is_active: true, may_withdraw: true }),
      ),
      on('POST', '/admin/masters/treatments/8/rates/92/deactivate', () =>
        json(200, { id: 92, version: 2, amount: '4000.00', effective_from: '2099-01-01', is_active: false, may_withdraw: false }),
      ),
      on('PUT', '/admin/masters/treatments/8/requirements', () =>
        json(200, { version: 2, items: [] }),
      ),
    )
    renderApp('/admin/masters?m=treatments')
    await userEvent.click(await within(await screen.findByRole('table', { name: 'Procedures and pricing' })).findByRole('button', { name: 'Edit Sample peel' }))
    const dialog = await screen.findByRole('dialog', { name: 'Edit procedure · Sample peel' })
    const d = within(dialog)
    expect(d.getByRole('combobox', { name: 'Pay before the queue' })).toHaveValue('')

    const history = await d.findByRole('table', { name: 'Rate history' })
    const now = (await within(history).findByText(/3,500\.00/)).closest('tr') as HTMLElement
    expect(within(now).getByText('In force')).toBeInTheDocument()
    expect(within(now).queryByRole('button')).not.toBeInTheDocument()
    const planned = within(history).getByText(/4,000\.00/).closest('tr') as HTMLElement
    expect(within(planned).getByText('Planned')).toBeInTheDocument()
    await userEvent.click(within(planned).getByRole('button', { name: 'Withdraw the rate from 2099-01-01' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/masters/treatments/8/rates/92/deactivate')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/admin/masters/treatments/8/rates/92/deactivate')[0]!.body).toEqual({ version: 1 })

    const add = d.getByRole('group', { name: 'Add a rate from date' })
    await userEvent.type(within(add).getByRole('textbox', { name: /New rate/ }), '4200')
    await userEvent.type(within(add).getByLabelText(/From date/), '2099-06-01')
    await userEvent.click(within(add).getByRole('button', { name: 'Add rate' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/masters/treatments/8/rates')).toHaveLength(1))
    const [rate] = callsTo(fetch, 'POST', '/admin/masters/treatments/8/rates')
    expect(rate!.body).toEqual({ amount: '4200', effective_from: '2099-06-01' })
    expect(rate!.headers['Idempotency-Key']).toBeTruthy()

    const details = d.getByRole('table', { name: 'Required details' })
    expect(await within(details).findByDisplayValue('Skin type')).toBeInTheDocument()
    await userEvent.click(d.getByRole('button', { name: 'Add a detail' }))
    await userEvent.type(d.getByRole('textbox', { name: 'Label, row 2' }), 'Area treated')
    await userEvent.selectOptions(d.getByRole('combobox', { name: 'Type, row 2' }), 'text')
    await userEvent.click(d.getByRole('button', { name: 'Save required details' }))
    await waitFor(() => expect(callsTo(fetch, 'PUT', '/admin/masters/treatments/8/requirements')).toHaveLength(1))
    expect(callsTo(fetch, 'PUT', '/admin/masters/treatments/8/requirements')[0]!.body).toEqual({
      version: 1,
      items: [
        { id: 1, label: 'Skin type', detail_type: 'choice', required: true, sort_order: 1 },
        { label: 'Area treated', detail_type: 'text', required: false, sort_order: null },
      ],
    })
  })
})

describe('import dialog', () => {
  const PREVIEW = {
    master: 'payment-modes', file_name: 'modes.xlsx',
    rows: [
      { row: 2, action: 'add', key: 'Voucher', errors: [] },
      { row: 3, action: 'update', key: 'Card', errors: [] },
      { row: 4, action: 'add', key: null, errors: [{ field: 'name', code: 'required', message: 'Name is required.' }] },
    ],
    counts: { rows: 3, add: 1, update: 1, unchanged: 0, errors: 1 },
  }

  it('previews the file with every row error, then saves the valid rows and reports the counts', async () => {
    const fetch = mastersApi(
      on('POST', '/admin/masters/payment-modes/import/preview', () => json(200, PREVIEW)),
      on('POST', '/admin/masters/payment-modes/import/save', () => json(200, { ...PREVIEW, saved: 2, skipped: 1 })),
    )
    renderApp('/admin/masters?m=payment-modes')
    await within(await screen.findByRole('table', { name: 'Payment modes' })).findByText('Card')
    await userEvent.click(screen.getByRole('button', { name: 'Import' }))
    const dialog = await screen.findByRole('dialog', { name: 'Import · Payment modes' })
    const d = within(dialog)
    expect(d.getByRole('button', { name: 'Download the template' })).toBeInTheDocument()
    const file = new File(['not really a workbook'], 'modes.xlsx', { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
    await userEvent.upload(d.getByLabelText(/Excel file/), file)
    await userEvent.click(d.getByRole('button', { name: 'Check the file' }))
    expect(await d.findByText('Name is required.')).toBeInTheDocument()
    expect(d.getByText(/3 rows: 1 to add, 1 to update, 0 unchanged, 1 with errors/)).toBeInTheDocument()
    const errors = d.getByRole('table', { name: 'Rows with errors' })
    expect(within(errors).getByText('4')).toBeInTheDocument()
    expect(fetch.mock.calls.filter(([u]) => String(u).endsWith('/import/save'))).toHaveLength(0)
    await userEvent.click(d.getByRole('button', { name: 'Save 2 rows, skip 1 with errors' }))
    expect(await d.findByText('Saved 2 rows; skipped 1.')).toBeInTheDocument()
    // Multipart bodies are not JSON: the calls are read directly.
    const saves = fetch.mock.calls.filter(([u]) => String(u) === '/api/v1/admin/masters/payment-modes/import/save')
    expect(saves).toHaveLength(1)
    const init = saves[0]![1] as RequestInit
    expect(init.body).toBeInstanceOf(FormData)
    expect((init.headers as Record<string, string>)['Idempotency-Key']).toBeTruthy()
  })

  it('is hidden when the setting masters.excel_import is off', async () => {
    mastersApi(on('GET', '/admin/masters', () => json(200, CATALOGUE.map((m) => ({ ...m, import_enabled: false })))))
    renderApp('/admin/masters?m=payment-modes')
    await within(await screen.findByRole('table', { name: 'Payment modes' })).findByText('Card')
    expect(screen.getByRole('form', { name: 'Add a value' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Import' })).not.toBeInTheDocument()
  })
})
