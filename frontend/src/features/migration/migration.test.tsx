import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-05-T4 (Master PRD F-05-T07; PRD #36 req. 10 to 12): Admin › Migration › Master review. AC4: each
// card, the value-map tabs and save, the sign-off dialog, the cleared note, hidden actions, and the
// loading, empty and error states. Invented data only.

const VIEW = 'migration.view'
const MANAGE = 'migration.manage'
const PATH = '/admin/migration/review'

const RUN = {
  id: 7, kind: 'trial', status: 'succeeded', operator: 'Test Admin', started_at: '2026-12-16T09:00:00Z',
  finished_at: '2026-12-16T09:01:00Z', masters_changed: true, issues: 3, stop_reason: null,
  tables: [
    { table: 'tbl_Treatment', read: 5, added: 5, updated: 0, unchanged: 0, archived: 5, issues: 1 },
    { table: 'Tbl_GSTper', read: 4, added: 4, updated: 0, unchanged: 0, archived: 4, issues: 1 },
  ],
}
const SIGNOFF_OPEN = {
  state: 'none', complete: false, open: { value_maps_without_target: 2, required_fields: 1 }, run_id: null,
  signed_by: null, signed_at: null, cleared_at: null, cleared_by: null,
}
const REVIEW = {
  version: 'rv-1',
  last_run: RUN,
  review_run_id: 7,
  masters: [
    { key: 'gst-rates', title: 'GST rates', admin_key: 'gst-rates', loaded: 4, active: 2, inactive: 2, needs_attention: 2, added_fields: [] },
    {
      key: 'treatments', title: 'Procedures and pricing', admin_key: 'treatments', loaded: 5, active: 5, inactive: 0, needs_attention: 1,
      added_fields: [
        { field: 'treatment_category_id', label: 'Category', required: true, missing: 1 },
        { field: 'consent_required', label: 'Consent required', required: false, missing: 0 },
      ],
    },
    { key: 'roles', title: 'Roles', admin_key: null, loaded: 2, active: 2, inactive: 0, needs_attention: 0, added_fields: [] },
  ],
  inactive: [
    { master: 'gst-rates', master_title: 'GST rates', record_id: 31, name: '7.5', legacy_table: 'Tbl_GSTper', legacy_key: '3',
      reasons: [{ rule: 'invalid_gst_rate', field: 'percent' }] },
    { master: 'gst-rates', master_title: 'GST rates', record_id: 32, name: '9', legacy_table: 'Tbl_GSTper', legacy_key: '4',
      reasons: [{ rule: 'inactive_in_source', field: null }] },
    { master: 'item-brands', master_title: 'Brands', record_id: 41, name: '(missing name)', legacy_table: 'Tbl_Brand', legacy_key: '2',
      reasons: [{ rule: 'required', field: 'name' }] },
  ],
  to_fill: [
    { master: 'treatments', field: 'treatment_category_id', label: 'Category', record_id: 55, name: 'Invented Mystery Service', proposed: null },
  ],
  inactive_total: 3,
  to_fill_total: 1,
  truncated: { inactive: false, to_fill: false },
  value_maps: [
    { kind: 'payment_mode', title: 'Payment modes', total: 3, without_target: 0, reviewed: 0 },
    { kind: 'bill_series', title: 'Bill number series', total: 2, without_target: 2, reviewed: 0 },
  ],
  seeded: [
    { master: 'genders', title: 'Genders', values: [{ id: 1, name: 'Not stated', is_active: true }] },
    { master: 'enquiry-sources', title: 'Enquiry sources', values: [{ id: 2, name: 'Walk-in', is_active: true }, { id: 3, name: 'Phone', is_active: true }] },
  ],
  signoff: SIGNOFF_OPEN,
}
const COMPLETE = { ...SIGNOFF_OPEN, complete: true, open: { value_maps_without_target: 0, required_fields: 0 } }

const PAYMENT_MAPS = {
  kind: 'payment_mode', title: 'Payment modes', not_a_value_allowed: true,
  targets: [{ id: 1, name: 'Cash' }, { id: 2, name: 'CARD' }],
  items: [
    { id: 11, kind: 'payment_mode', old_value: 'Cash', source: 'Tbl_PaymentDetails.mode', row_count: 3, target_id: 1, target_name: 'Cash',
      not_a_value: false, proposed_by: 'rule', reviewed: false, version: 1 },
    { id: 12, kind: 'payment_mode', old_value: 'UPI', source: 'Tbl_PaymentDetails.mode', row_count: 1, target_id: 3, target_name: 'UPI',
      not_a_value: false, proposed_by: 'created', reviewed: true, version: 2 },
    { id: 13, kind: 'payment_mode', old_value: 'NIL', source: 'Tbl_PaymentDetails.mode', row_count: 2, target_id: null, target_name: null,
      not_a_value: true, proposed_by: 'rule', reviewed: false, version: 1 },
  ],
}
const SERIES_MAPS = {
  kind: 'bill_series', title: 'Bill number series', not_a_value_allowed: false, targets: [{ id: 5, name: 'Procedure' }],
  items: [
    { id: 21, kind: 'bill_series', old_value: 'BillNo', source: 'Tbl_Codes.Ruby_CodeName', row_count: 1, target_id: null, target_name: null,
      not_a_value: false, proposed_by: 'none', reviewed: false, version: 4 },
  ],
}

function signedIn(permissions: string[]): Route {
  return on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
}

function reviewApi(permissions: string[] = [VIEW, MANAGE, 'masters.view'], review: unknown = REVIEW, ...more: Route[]) {
  return fakeFetch(
    ...more,
    signedIn(permissions),
    on('GET', '/auth/me', () => json(200, { ...ME, permissions })),
    on('GET', '/admin/migration/review', () => json(200, review)),
    on('GET', '/admin/migration/value-maps?kind=payment_mode', () => json(200, PAYMENT_MAPS)),
    on('GET', '/admin/migration/value-maps?kind=bill_series', () => json(200, SERIES_MAPS)),
  )
}

const card = (name: string) => screen.getByRole('region', { name })

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('menu and access', () => {
  it('shows Setup › Migration with migration.view', async () => {
    reviewApi()
    renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByRole('link', { name: 'Migration' })).toHaveAttribute('href', PATH)
  })

  it('hides the entry and the screen without migration.view', async () => {
    fakeFetch(signedIn(['audit.view']))
    renderApp(PATH)
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
    expect(within(screen.getByRole('navigation', { name: 'Main menu' })).queryByRole('link', { name: 'Migration' })).not.toBeInTheDocument()
  })
})

describe('states', () => {
  it('shows a loading state while the review loads', async () => {
    fakeFetch(signedIn([VIEW]), on('GET', '/admin/migration/review', () => new Promise<Response>(() => {}) as unknown as Response))
    renderApp(PATH)
    expect(await screen.findByText('Loading the master review…')).toBeInTheDocument()
  })

  it('shows an empty state before any run', async () => {
    reviewApi([VIEW], { ...REVIEW, last_run: null, review_run_id: null, masters: [], inactive: [], to_fill: [], value_maps: [], seeded: [] })
    renderApp(PATH)
    expect(await screen.findByText('No migration run yet')).toBeInTheDocument()
  })

  it('shows an error with a retry', async () => {
    let calls = 0
    fakeFetch(
      signedIn([VIEW]),
      on('GET', '/admin/migration/review', () => {
        calls += 1
        return calls === 1 ? json(500, { error: { code: 'server_error', message: 'Something went wrong. Please try again.' } }) : json(200, REVIEW)
      }),
      on('GET', '/admin/migration/value-maps?kind=payment_mode', () => json(200, PAYMENT_MAPS)),
    )
    renderApp(PATH)
    expect(await screen.findByText('Something went wrong. Please try again.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Last run' })).toBeInTheDocument()
  })

  it('shows loading, empty and error states in the value-map tab', async () => {
    fakeFetch(
      signedIn([VIEW]),
      on('GET', '/auth/me', () => json(200, { ...ME, permissions: [VIEW] })),
      on('GET', '/admin/migration/review', () => json(200, REVIEW)),
      on('GET', '/admin/migration/value-maps?kind=payment_mode', () => json(500, { error: { code: 'server_error', message: 'Maps are down.' } })),
      on('GET', '/admin/migration/value-maps?kind=bill_series', () => json(200, { ...SERIES_MAPS, items: [] })),
    )
    renderApp(PATH)
    expect(await screen.findByText('Maps are down.')).toBeInTheDocument()
    await userEvent.click(within(screen.getByRole('navigation', { name: 'Value map kinds' })).getByRole('link', { name: /Bill number series/ }))
    expect(await screen.findByText('No old values found')).toBeInTheDocument()
  })
})

describe('cards', () => {
  it('shows the last run with its counts per source table', async () => {
    reviewApi()
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Last run' })
    const run = card('Last run')
    expect(within(run).getByText('Trial run')).toBeInTheDocument()
    expect(within(run).getByText('Succeeded')).toBeInTheDocument()
    const table = within(run).getByRole('table', { name: 'Counts per source table' })
    expect(within(table).getByText('tbl_Treatment')).toBeInTheDocument()
    expect(within(table).getAllByRole('row')).toHaveLength(3)
  })

  it('shows each master with its counts and a link to where it is changed', async () => {
    reviewApi()
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Masters loaded' })
    const table = within(card('Masters loaded')).getByRole('table', { name: 'Masters loaded' })
    const gst = within(table).getByText('GST rates').closest('tr') as HTMLElement
    expect(within(gst).getAllByRole('cell').map((c) => c.textContent)).toEqual(['GST rates', '4', '2', '2', '2', 'Open in Masters'])
    expect(within(gst).getByRole('link', { name: 'Open GST rates in Masters and pricing' })).toHaveAttribute('href', '/admin/masters?m=gst-rates')
    const roles = within(table).getByText('Roles').closest('tr') as HTMLElement
    expect(within(roles).queryByRole('link')).not.toBeInTheDocument() // no Admin › Masters list
  })

  it('lists the fields to fill and the records that need them', async () => {
    reviewApi()
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Fields to fill' })
    const fields = within(card('Fields to fill'))
    const added = fields.getByRole('table', { name: 'Added fields' })
    const category = within(added).getByText('Category').closest('tr') as HTMLElement
    expect(within(category).getByText('Before sign-off')).toBeInTheDocument()
    expect(within(category).getByText('1')).toBeInTheDocument()
    expect(within(added).getByText('Consent required').closest('tr')).toHaveTextContent('To confirm')
    const records = fields.getByRole('table', { name: 'Records with a field to fill' })
    expect(within(records).getByText('Invented Mystery Service')).toBeInTheDocument()
    expect(within(records).getByText('No proposal')).toBeInTheDocument()
  })

  it('lists the values loaded inactive with the reason and filters them by master', async () => {
    reviewApi()
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Loaded inactive' })
    const inactive = within(card('Loaded inactive'))
    expect(inactive.getByText('Not a valid GST rate (percent)')).toBeInTheDocument()
    expect(inactive.getByText('Inactive in the current application')).toBeInTheDocument()
    expect(inactive.getByText('A required value was empty (name)')).toBeInTheDocument()
    await userEvent.selectOptions(inactive.getByRole('combobox', { name: 'Show master' }), 'item-brands')
    expect(inactive.queryByText('Not a valid GST rate (percent)')).not.toBeInTheDocument()
    expect(inactive.getByText('A required value was empty (name)')).toBeInTheDocument()
  })

  it('says when the inactive list or the records to fill are cut short', async () => {
    reviewApi([VIEW], { ...REVIEW, truncated: { inactive: true, to_fill: true }, inactive_total: 812, to_fill_total: 640 })
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Loaded inactive' })
    expect(within(card('Loaded inactive')).getByText('Showing the first 3 of 812 values loaded inactive.')).toBeInTheDocument()
    expect(within(card('Fields to fill')).getByText('Showing the first 1 of 640 records with a field to fill.')).toBeInTheDocument()
  })

  it('says nothing about a cut when the lists are whole', async () => {
    reviewApi([VIEW], { ...REVIEW, truncated: { inactive: false, to_fill: false }, inactive_total: 3, to_fill_total: 1 })
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Loaded inactive' })
    expect(screen.queryByText(/Showing the first/)).not.toBeInTheDocument()
  })

  it('shows empty inactive and field lists', async () => {
    reviewApi([VIEW], { ...REVIEW, inactive: [], to_fill: [], masters: REVIEW.masters.map((m) => ({ ...m, added_fields: [] })), seeded: [] })
    renderApp(PATH)
    expect(await screen.findByText('Nothing was loaded inactive')).toBeInTheDocument()
    expect(screen.getByText('No added fields to fill')).toBeInTheDocument()
    expect(screen.getByText('No list was seeded')).toBeInTheDocument()
  })

  it('lists the seeded lists with their values', async () => {
    reviewApi()
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Seeded lists' })
    const seeded = within(card('Seeded lists'))
    expect(seeded.getByText('Enquiry sources')).toBeInTheDocument()
    expect(seeded.getByText('Walk-in')).toBeInTheDocument()
    expect(seeded.getByText('Not stated')).toBeInTheDocument()
  })
})

describe('value maps', () => {
  it('shows a tab per kind and the old values with their counts and status', async () => {
    reviewApi()
    renderApp(PATH)
    const tabs = await screen.findByRole('navigation', { name: 'Value map kinds' })
    const links = within(tabs).getAllByRole('link')
    expect(links.map((l) => l.textContent)).toEqual(['Payment modes', 'Bill number series (2 open)'])
    expect(links[0]).toHaveAttribute('aria-current', 'page')
    expect(links[1]).toHaveAttribute('href', `${PATH}?kind=bill_series`)
    const table = await screen.findByRole('table', { name: 'Payment modes value map' })
    const cash = within(table).getByText('Cash', { selector: 'div' }).closest('tr') as HTMLElement
    expect(within(cash).getByText('Proposed')).toBeInTheDocument()
    expect(within(table).getByText('UPI', { selector: 'div' }).closest('tr')).toHaveTextContent('Reviewed')
    expect(within(table).getByText('NIL', { selector: 'div' }).closest('tr')).toHaveTextContent('Not a value')
  })

  it('opens another kind from its tab', async () => {
    reviewApi()
    renderApp(`${PATH}?kind=bill_series`)
    const table = await screen.findByRole('table', { name: 'Bill number series value map' })
    expect(within(table).getByText('Needs a value')).toBeInTheDocument()
  })

  it('saves a changed value with the version loaded', async () => {
    const fetch = reviewApi(undefined, REVIEW,
      on('PATCH', '/admin/migration/value-maps/11', () => json(200, { ...PAYMENT_MAPS.items[0], target_id: 2, target_name: 'CARD', reviewed: true, version: 2 })),
    )
    renderApp(PATH)
    const select = await screen.findByRole('combobox', { name: 'Value for Cash' })
    const save = screen.getByRole('button', { name: 'Save Cash' })
    expect(save).toBeDisabled() // nothing changed yet
    await userEvent.selectOptions(select, 'CARD')
    expect(save).toBeEnabled()
    await userEvent.click(save)
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/admin/migration/value-maps/11')).toHaveLength(1))
    expect(callsTo(fetch, 'PATCH', '/admin/migration/value-maps/11')[0]!.body).toEqual({ target_id: 2, version: 1 })
  })

  it('marks an old value as not a value', async () => {
    const fetch = reviewApi(undefined, REVIEW,
      on('PATCH', '/admin/migration/value-maps/11', () => json(200, { ...PAYMENT_MAPS.items[0], target_id: null, target_name: null, not_a_value: true, reviewed: true, version: 2 })),
    )
    renderApp(PATH)
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Value for Cash' }), 'Not a value (leave out)')
    await userEvent.click(screen.getByRole('button', { name: 'Save Cash' }))
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/admin/migration/value-maps/11')).toHaveLength(1))
    expect(callsTo(fetch, 'PATCH', '/admin/migration/value-maps/11')[0]!.body).toEqual({ not_a_value: true, version: 1 })
  })

  it('shows the server message when the version is out of date, and reloads the list', async () => {
    let loads = 0
    const fetch = fakeFetch(
      signedIn([VIEW, MANAGE]),
      on('GET', '/auth/me', () => json(200, { ...ME, permissions: [VIEW, MANAGE] })),
      on('GET', '/admin/migration/review', () => json(200, REVIEW)),
      on('GET', '/admin/migration/value-maps?kind=payment_mode', () => {
        loads += 1
        return json(200, PAYMENT_MAPS)
      }),
      on('PATCH', '/admin/migration/value-maps/11', () =>
        json(409, { error: { code: 'stale_record', message: 'This record was changed by someone else. Reload it and try again.' } }),
      ),
    )
    renderApp(PATH)
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Value for Cash' }), 'CARD')
    await userEvent.click(screen.getByRole('button', { name: 'Save Cash' }))
    expect(await screen.findByText('This record was changed by someone else. Reload it and try again.')).toBeInTheDocument()
    await waitFor(() => expect(loads).toBeGreaterThan(1))
    expect(callsTo(fetch, 'PATCH', '/admin/migration/value-maps/11')).toHaveLength(1)
  })

  it('offers no "not a value" for a list that must be mapped (bill number series, role templates)', async () => {
    const series = {
      ...SERIES_MAPS,
      items: [{ ...SERIES_MAPS.items[0]!, old_value: 'BillNoOld', not_a_value: true, proposed_by: 'rule' }],
    }
    reviewApi(undefined, REVIEW, on('GET', '/admin/migration/value-maps?kind=bill_series', () => json(200, series)))
    renderApp(`${PATH}?kind=bill_series`)
    const select = await screen.findByRole('combobox', { name: 'Value for BillNoOld' })
    const labels = within(select).getAllByRole('option').map((o) => o.textContent)
    expect(labels).not.toContain('Not a value (leave out)')
    expect(labels).toContain('Procedure')
    // An entry left as "not a value" before the rule still needs a value.
    expect(select).toHaveValue('')
    const row = select.closest('tr') as HTMLElement
    expect(within(row).getByText('Needs a value')).toBeInTheDocument()
  })

  it('shows the map read-only without migration.manage', async () => {
    reviewApi([VIEW])
    renderApp(PATH)
    const table = await screen.findByRole('table', { name: 'Payment modes value map' })
    expect(within(table).queryByRole('combobox')).not.toBeInTheDocument()
    expect(within(table).queryByRole('button')).not.toBeInTheDocument()
    expect(within(table).getByText('NIL', { selector: 'div' }).closest('tr')).toHaveTextContent('Not a value (left out)')
  })
})

describe('sign-off', () => {
  it('is not offered while the review is incomplete, and says what is open', async () => {
    reviewApi()
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Sign-off' })
    const signoff = within(card('Sign-off'))
    expect(signoff.getByText('Not signed off')).toBeInTheDocument()
    expect(signoff.getByText(/2 value map entries need a value and 1 required field is still empty/)).toBeInTheDocument()
    expect(signoff.getByRole('button', { name: 'Sign off the review' })).toBeDisabled()
  })

  it('asks for confirmation and sends the run with a request id', async () => {
    const fetch = reviewApi(undefined, { ...REVIEW, signoff: COMPLETE },
      on('POST', '/admin/migration/review/sign-off', () => json(201, { ...COMPLETE, state: 'signed' })),
    )
    renderApp(PATH)
    await userEvent.click(await screen.findByRole('button', { name: 'Sign off the review' }))
    const dialog = await screen.findByRole('dialog', { name: 'Sign off the master review' })
    expect(callsTo(fetch, 'POST', '/admin/migration/review/sign-off')).toHaveLength(0)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Sign off' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/migration/review/sign-off')).toHaveLength(1))
    const call = callsTo(fetch, 'POST', '/admin/migration/review/sign-off')[0]!
    expect(call.body).toEqual({ run_id: 7, review_version: 'rv-1' })
    expect(call.headers['Idempotency-Key']).toMatch(/\S{8,}/)
  })

  it('shows the server refusal in the dialog', async () => {
    reviewApi(undefined, { ...REVIEW, signoff: COMPLETE },
      on('POST', '/admin/migration/review/sign-off', () =>
        json(409, { error: { code: 'review_incomplete', message: 'The master review is not complete: 1 value map entries without a value, 0 required fields to fill.' } }),
      ),
    )
    renderApp(PATH)
    await userEvent.click(await screen.findByRole('button', { name: 'Sign off the review' }))
    const dialog = await screen.findByRole('dialog', { name: 'Sign off the master review' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Sign off' }))
    expect(await within(dialog).findByText(/The master review is not complete/)).toBeInTheDocument()
  })

  it('shows a reload message when the review is out of date, and reloads it', async () => {
    let loads = 0
    fakeFetch(
      signedIn([VIEW, MANAGE]),
      on('GET', '/auth/me', () => json(200, { ...ME, permissions: [VIEW, MANAGE] })),
      on('GET', '/admin/migration/review', () => {
        loads += 1
        return json(200, { ...REVIEW, version: `rv-${loads}`, signoff: COMPLETE })
      }),
      on('GET', '/admin/migration/value-maps?kind=payment_mode', () => json(200, PAYMENT_MAPS)),
      on('POST', '/admin/migration/review/sign-off', () =>
        json(409, { error: { code: 'stale_record', message: 'This record was changed by someone else. Reload it and try again.' } }),
      ),
    )
    renderApp(PATH)
    await userEvent.click(await screen.findByRole('button', { name: 'Sign off the review' }))
    const dialog = await screen.findByRole('dialog', { name: 'Sign off the master review' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Sign off' }))
    expect(await within(dialog).findByText(/The review has changed since you opened it/)).toBeInTheDocument()
    const before = loads
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reload the review' }))
    await waitFor(() => expect(loads).toBeGreaterThan(before))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('closes the dialog with Escape and sends nothing', async () => {
    const fetch = reviewApi(undefined, { ...REVIEW, signoff: COMPLETE })
    renderApp(PATH)
    await userEvent.click(await screen.findByRole('button', { name: 'Sign off the review' }))
    await screen.findByRole('dialog', { name: 'Sign off the master review' })
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/admin/migration/review/sign-off')).toHaveLength(0)
  })

  it('shows who signed and when, with no sign-off action', async () => {
    reviewApi(undefined, {
      ...REVIEW,
      signoff: { ...COMPLETE, state: 'signed', run_id: 7, signed_by: 'Test Admin', signed_at: '2026-12-16T10:00:00Z' },
    })
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Sign-off' })
    const signoff = within(card('Sign-off'))
    expect(signoff.getByText('Signed off')).toBeInTheDocument()
    expect(signoff.getByText(/Signed off by/)).toHaveTextContent('Test Admin')
    expect(signoff.queryByRole('button', { name: 'Sign off the review' })).not.toBeInTheDocument()
  })

  it('shows a note when a later run or a change cleared the sign-off', async () => {
    reviewApi(undefined, {
      ...REVIEW,
      signoff: { ...COMPLETE, state: 'cleared', run_id: 5, signed_by: 'Test Admin', signed_at: '2026-12-16T10:00:00Z', cleared_at: '2026-12-16T11:00:00Z', cleared_by: 'run' },
    })
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Sign-off' })
    const signoff = within(card('Sign-off'))
    expect(signoff.getByText('Sign-off cleared')).toBeInTheDocument()
    expect(signoff.getByText(/because a later run changed a master/)).toBeInTheDocument()
    expect(signoff.getByRole('button', { name: 'Sign off the review' })).toBeEnabled()
  })

  it('hides the sign-off action without migration.manage', async () => {
    reviewApi([VIEW], { ...REVIEW, signoff: COMPLETE })
    renderApp(PATH)
    await screen.findByRole('heading', { name: 'Sign-off' })
    expect(screen.queryByRole('button', { name: 'Sign off the review' })).not.toBeInTheDocument()
  })
})
