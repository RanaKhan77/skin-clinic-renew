import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, fakeFetch, json, ME, on, token, type Route } from '../../test/fakeApi'
import { renderApp } from '../../test/renderApp'

// F-02-T05: Admin › Users and roles, Admin › Branches and locations. Invented data only.

const ALL_ADMIN = [
  'admin.branches.view',
  'admin.branches.manage',
  'admin.users.view',
  'admin.users.manage',
  'admin.roles.manage',
]

const ROLES = [
  {
    id: 1, code: 'admin', name: 'Organisation admin', description: null, is_active: true, is_seeded: true,
    permission_codes: ['admin.users.manage', 'admin.users.view'], version: 1,
  },
  { id: 2, code: 'reception', name: 'Receptionist', description: null, is_active: true, is_seeded: true, permission_codes: [], version: 3 },
]
const PERMISSIONS = [
  {
    module: 'admin',
    title: 'Branches, users, roles, settings',
    permissions: [
      { id: 1, code: 'admin.users.view', description: 'View users and roles' },
      { id: 2, code: 'admin.users.manage', description: 'Manage users' },
    ],
  },
]
const user = (over: Record<string, unknown>) => ({
  id: 0, username: '', full_name: '', mobile: null, email: null, all_branches: false, role_ids: [2],
  branch_ids: [11], default_branch_id: 11, department_ids: [], is_blocked: false, must_change_password: false,
  is_active: true, last_sign_in_at: null, version: 1, ...over,
})
const USERS = [
  user({ id: 1, username: 'test.admin', full_name: 'Test Admin', all_branches: true, role_ids: [1], branch_ids: [] }),
  user({ id: 2, username: 'desk.one', full_name: 'Desk Person', mobile: '9000000002', is_blocked: true }),
  user({ id: 3, username: 'room.two', full_name: 'Room Person', mobile: '9000000003', version: 4 }),
]
const branch = (over: Record<string, unknown>) => ({
  id: 0, code: '', name: '', kind: 'clinic', address: null, gstin: null, state_id: null, phone: null, email: null,
  drug_licence_numbers: null, time_zone: 'Asia/Kolkata', is_active: true, version: 1, ...over,
})
const BRANCHES = [
  branch({ id: 11, code: 'TB1', name: 'Test Branch One', address: '1 Test Road', version: 2 }),
  branch({ id: 12, code: 'TB2', name: 'Test Branch Two', is_active: false }),
]
const DEPARTMENTS = [{ id: 31, branch_id: 11, code: 'TD1', name: 'Test Department', is_active: true, version: 1 }]
const LICENCE_OK = {
  licence_holder: 'Test Holder', support_ends_on: null, users_active: 3, users_allowed: 10, branches_active: 1,
  branches_allowed: 5, over_users: false, over_branches: false, warn_enabled: true,
}

function signedIn(permissions: string[] = ALL_ADMIN): Route {
  return on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))
}

function adminApi(...overrides: Route[]) {
  return fakeFetch(
    ...overrides,
    signedIn(),
    on('GET', '/admin/users', () => json(200, USERS)),
    on('GET', '/admin/roles', () => json(200, ROLES)),
    on('GET', '/admin/permissions', () => json(200, PERMISSIONS)),
    on('GET', '/admin/licence-status', () => json(200, LICENCE_OK)),
    on('GET', '/admin/branches', () => json(200, BRANCHES)),
    on('GET', '/admin/branches/options', () => json(200, { kinds: ['clinic'], outside_enabled: false })),
    on('GET', '/admin/branches/11/departments', () => json(200, DEPARTMENTS)),
    on('GET', '/admin/branches/12/departments', () => json(200, [])),
  )
}

// Names may also show in the shell (the signed-in user), so rows are found inside the list.
const listOf = () => screen.getByRole('table', { name: /^(Users|Branches and locations)$/ })
const inList = (name: string) => within(listOf()).queryByText(name)
const rowOf = (name: string) => within(listOf()).getByText(name).closest('tr') as HTMLElement

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('Setup menu', () => {
  it('shows Users & roles and Branches & locations to a user with the view permissions', async () => {
    adminApi()
    renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByText('Setup')).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Users & roles' })).toHaveAttribute('href', '/admin/users')
    expect(within(nav).getByRole('link', { name: 'Branches & locations' })).toHaveAttribute('href', '/admin/locations')
  })

  it('hides both entries, and the screens, from a user without them', async () => {
    fakeFetch(signedIn(['audit.view']))
    renderApp('/admin/users')
    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    expect(within(nav).queryByRole('link', { name: 'Users & roles' })).not.toBeInTheDocument()
    expect(within(nav).queryByRole('link', { name: 'Branches & locations' })).not.toBeInTheDocument()
  })
})

describe('Users and roles', () => {
  it('shows a loading state, then the users with roles, branches and status', async () => {
    // The list answers only once the loading state has been seen, so the check does not race it.
    let release: () => void = () => undefined
    const gate = new Promise<void>((done) => (release = done))
    const slowUsers: Route = (url, init) =>
      url === '/api/v1/admin/users' && (init.method ?? 'GET') === 'GET'
        ? (gate.then(() => json(200, USERS)) as unknown as Response)
        : undefined
    adminApi(slowUsers)
    renderApp('/admin/users')
    expect(await screen.findByRole('heading', { name: 'Users and roles' })).toBeInTheDocument()
    expect(await screen.findByText('Loading users…')).toBeInTheDocument()
    release()
    const desk = within(await screen.findByRole('table', { name: 'Users' })).getByText('Desk Person').closest('tr') as HTMLElement
    expect(within(desk).getByText('Receptionist')).toBeInTheDocument()
    expect(within(desk).getByText('TB1')).toBeInTheDocument()
    expect(within(desk).getByText('Blocked')).toBeInTheDocument()
    expect(within(rowOf('Test Admin')).getByText('All branches')).toBeInTheDocument()
  })

  it('shows an empty state', async () => {
    adminApi(on('GET', '/admin/users', () => json(200, [])))
    renderApp('/admin/users')
    expect(await screen.findByText('No users yet')).toBeInTheDocument()
  })

  it('shows an error state with a retry', async () => {
    adminApi(on('GET', '/admin/users', () => json(500, { error: { code: 'boom', message: 'Server problem.' } })))
    renderApp('/admin/users')
    const alert = await screen.findByText('This could not be loaded')
    expect(alert.closest('[role="alert"]')).toHaveTextContent('Server problem.')
    expect(within(alert.closest('[role="alert"]') as HTMLElement).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('filters by search, role and blocked, with counts', async () => {
    adminApi()
    renderApp('/admin/users')
    await screen.findByText('Desk Person')
    const filters = screen.getByRole('group', { name: 'Filter' })
    expect(within(filters).getByRole('button', { name: /All 3/ })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(within(filters).getByRole('button', { name: /Blocked 1/ }))
    expect(inList('Desk Person')).toBeInTheDocument()
    expect(inList('Room Person')).not.toBeInTheDocument()
    await userEvent.click(within(filters).getByRole('button', { name: /Organisation admin 1/ }))
    expect(inList('Test Admin')).toBeInTheDocument()
    expect(inList('Desk Person')).not.toBeInTheDocument()
    await userEvent.click(within(filters).getByRole('button', { name: /All 3/ }))
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search name, mobile or role' }), '9000000003')
    expect(inList('Room Person')).toBeInTheDocument()
    expect(inList('Desk Person')).not.toBeInTheDocument()
    expect(screen.getByText('1 user')).toBeInTheDocument()
  })

  it('shows the licence warning when active users exceed the licence', async () => {
    adminApi(on('GET', '/admin/licence-status', () => json(200, { ...LICENCE_OK, users_allowed: 2, over_users: true })))
    renderApp('/admin/users')
    expect(await screen.findByText(/3 active users; the licence allows 2\./)).toBeInTheDocument()
    expect(screen.getByText(/Nothing is blocked/)).toBeInTheDocument()
  })

  it('hides every change action from a user who may only view', async () => {
    fakeFetch(
      signedIn(['admin.users.view']),
      on('GET', '/admin/users', () => json(200, USERS)),
      on('GET', '/admin/roles', () => json(200, ROLES)),
      on('GET', '/admin/permissions', () => json(200, PERMISSIONS)),
      on('GET', '/admin/licence-status', () => json(200, LICENCE_OK)),
    )
    renderApp('/admin/users')
    await screen.findByText('Desk Person')
    await screen.findByRole('table', { name: 'Permissions by role' })
    expect(screen.queryByRole('button', { name: 'Add user' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Edit / })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Block |^Unblock / })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Reset password/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save permissions' })).not.toBeInTheDocument()
    expect(screen.queryAllByRole('checkbox')).toHaveLength(0)
  })

  it('adds a user with roles, a branch, a department and a temporary password', async () => {
    const fetch = adminApi(on('POST', '/admin/users', () => json(201, user({ id: 9, username: 'new.one', full_name: 'New Person' }))))
    renderApp('/admin/users')
    await screen.findByText('Desk Person')
    await userEvent.click(screen.getByRole('button', { name: 'Add user' }))
    const dialog = await screen.findByRole('dialog', { name: 'New user' })
    const d = within(dialog)
    await userEvent.type(d.getByLabelText(/Full name/), 'New Person')
    await userEvent.type(d.getByLabelText(/Username/), 'new.one')
    await userEvent.type(d.getByLabelText(/Mobile/), '9000000009')
    await userEvent.click(d.getByRole('checkbox', { name: 'Receptionist' }))
    await userEvent.click(d.getByRole('checkbox', { name: 'TB1 · Test Branch One' }))
    await userEvent.click(await d.findByRole('checkbox', { name: 'Test Department (TB1)' }))
    await userEvent.type(d.getByLabelText(/Temporary password/), 'Temp-pass-77')
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    const [call] = callsTo(fetch, 'POST', '/admin/users')
    expect(call?.body).toEqual({
      full_name: 'New Person', username: 'new.one', mobile: '9000000009', email: null, role_ids: [2],
      all_branches: false, branch_ids: [11], default_branch_id: 11, department_ids: [31], temporary_password: 'Temp-pass-77',
    })
    expect(call?.headers['Idempotency-Key']).toBeTruthy()
  })

  it('sends no default branch for an all-branches user, on create and on edit (correction F1)', async () => {
    const fetch = adminApi(
      on('POST', '/admin/users', () => json(201, user({ id: 9, full_name: 'Every Branch Person', all_branches: true, branch_ids: [] }))),
      on('PATCH', '/admin/users/1', () => json(200, USERS[0])),
    )
    renderApp('/admin/users')
    await screen.findByText('Desk Person')
    await userEvent.click(screen.getByRole('button', { name: 'Add user' }))
    let d = within(await screen.findByRole('dialog', { name: 'New user' }))
    await userEvent.type(d.getByLabelText(/Full name/), 'Every Branch Person')
    await userEvent.type(d.getByLabelText(/Username/), 'every.branch')
    await userEvent.click(d.getByRole('checkbox', { name: 'Receptionist' }))
    await userEvent.click(d.getByRole('checkbox', { name: 'All branches' }))
    expect(d.queryByLabelText('Default branch')).not.toBeInTheDocument()
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/users')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/admin/users')[0]?.body).toMatchObject({ all_branches: true, branch_ids: [], default_branch_id: null })
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

    // An existing all-branches user whose record still names a default branch (fixture: 11).
    await userEvent.click(screen.getByRole('button', { name: 'Edit Test Admin' }))
    d = within(await screen.findByRole('dialog', { name: 'Edit user · Test Admin' }))
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/admin/users/1')).toHaveLength(1))
    expect(callsTo(fetch, 'PATCH', '/admin/users/1')[0]?.body).toMatchObject({ all_branches: true, branch_ids: [], default_branch_id: null })
  })

  it('checks the user form on the screen before calling the server', async () => {
    const fetch = adminApi()
    renderApp('/admin/users')
    await screen.findByText('Desk Person')
    await userEvent.click(screen.getByRole('button', { name: 'Add user' }))
    const d = within(await screen.findByRole('dialog', { name: 'New user' }))
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    expect(await d.findByText('Enter the full name')).toBeInTheDocument()
    expect(d.getByText('Pick at least one role')).toBeInTheDocument()
    expect(d.getByText('Pick at least one branch, or all branches')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/admin/users')).toHaveLength(0)
  })

  it('edits a user and sends the version it loaded', async () => {
    const fetch = adminApi(on('PATCH', '/admin/users/3', () => json(200, user({ id: 3, full_name: 'Room Person Two', version: 5 }))))
    renderApp('/admin/users')
    await screen.findByText('Room Person')
    await userEvent.click(screen.getByRole('button', { name: 'Edit Room Person' }))
    const d = within(await screen.findByRole('dialog', { name: 'Edit user · Room Person' }))
    const name = d.getByLabelText(/Full name/)
    await userEvent.clear(name)
    await userEvent.type(name, 'Room Person Two')
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/admin/users/3')).toHaveLength(1))
    expect(callsTo(fetch, 'PATCH', '/admin/users/3')[0]?.body).toMatchObject({ full_name: 'Room Person Two', version: 4 })
  })

  it('reads /auth/me again after the signed-in user saves their own record, so the menu refreshes (repair R4)', async () => {
    const fetch = adminApi(
      on('GET', '/auth/me', () => json(200, { ...ME, permissions: ALL_ADMIN })),
      on('PATCH', '/admin/users/1', () => json(200, user({ ...USERS[0], version: 2 }))),
    )
    renderApp('/admin/users')
    await screen.findByText('Room Person')
    const before = callsTo(fetch, 'GET', '/auth/me').length
    await userEvent.click(screen.getByRole('button', { name: 'Edit Test Admin' }))
    const d = within(await screen.findByRole('dialog', { name: 'Edit user · Test Admin' }))
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/admin/users/1')).toHaveLength(1))
    await waitFor(() => expect(callsTo(fetch, 'GET', '/auth/me')).toHaveLength(before + 1))
  })

  it('does not read /auth/me again after saving someone else (repair R4)', async () => {
    const fetch = adminApi(
      on('GET', '/auth/me', () => json(200, { ...ME, permissions: ALL_ADMIN })),
      on('PATCH', '/admin/users/3', () => json(200, user({ ...USERS[2], version: 5 }))),
    )
    renderApp('/admin/users')
    await screen.findByText('Room Person')
    const before = callsTo(fetch, 'GET', '/auth/me').length
    await userEvent.click(screen.getByRole('button', { name: 'Edit Room Person' }))
    const d = within(await screen.findByRole('dialog', { name: 'Edit user · Room Person' }))
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/admin/users/3')).toHaveLength(1))
    expect(await screen.findByText('Room Person saved.')).toBeInTheDocument()
    expect(callsTo(fetch, 'GET', '/auth/me')).toHaveLength(before)
  })

  it('blocks after confirmation and unblocks', async () => {
    const fetch = adminApi(
      on('POST', '/admin/users/3/block', () => json(200, user({ id: 3, is_blocked: true }))),
      on('POST', '/admin/users/2/unblock', () => json(200, user({ id: 2, is_blocked: false }))),
    )
    renderApp('/admin/users')
    await screen.findByText('Room Person')
    expect(screen.queryByRole('button', { name: 'Block Test Admin' })).not.toBeInTheDocument() // not yourself
    await userEvent.click(screen.getByRole('button', { name: 'Block Room Person' }))
    const d = within(await screen.findByRole('dialog', { name: 'Block Room Person?' }))
    await userEvent.click(d.getByRole('button', { name: 'Block' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/users/3/block')).toHaveLength(1))
    await userEvent.click(screen.getByRole('button', { name: 'Unblock Desk Person' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/users/2/unblock')).toHaveLength(1))
  })

  it('sets a temporary password and shows the server strength message', async () => {
    let first = true
    const fetch = adminApi(
      on('POST', '/admin/users/3/reset-password', () => {
        if (first) {
          first = false
          return json(422, { error: { code: 'weak_password', message: 'Password must be at least 10 characters.', field: 'temporary_password' } })
        }
        return json(200, user({ id: 3, must_change_password: true }))
      }),
    )
    renderApp('/admin/users')
    await screen.findByText('Room Person')
    await userEvent.click(screen.getByRole('button', { name: 'Reset password for Room Person' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reset password · Room Person' })
    const d = within(dialog)
    await userEvent.type(d.getByLabelText(/Temporary password/), 'short1')
    await userEvent.click(d.getByRole('button', { name: 'Set password' }))
    expect(await d.findByText('Password must be at least 10 characters.')).toBeInTheDocument()
    await userEvent.clear(d.getByLabelText(/Temporary password/))
    await userEvent.type(d.getByLabelText(/Temporary password/), 'Longer-temp-99')
    await userEvent.click(d.getByRole('button', { name: 'Set password' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(callsTo(fetch, 'POST', '/admin/users/3/reset-password')[1]?.body).toEqual({ temporary_password: 'Longer-temp-99' })
  })
})

describe('Permissions by role', () => {
  it('shows one column per role, permissions grouped by module, and saves the changed roles with versions', async () => {
    const fetch = adminApi(
      on('PUT', '/admin/roles/matrix', () => json(200, [{ ...ROLES[1], permission_codes: ['admin.users.manage'], version: 4 }])),
    )
    renderApp('/admin/users')
    const table = await screen.findByRole('table', { name: 'Permissions by role' })
    const t = within(table)
    expect(t.getByRole('columnheader', { name: 'Organisation admin' })).toBeInTheDocument()
    expect(t.getByRole('columnheader', { name: 'Receptionist' })).toBeInTheDocument()
    expect(t.getByRole('rowheader', { name: 'Branches, users, roles, settings' })).toBeInTheDocument()
    expect(t.getByRole('checkbox', { name: 'Manage users · Organisation admin' })).toBeChecked()
    const save = screen.getByRole('button', { name: 'Save permissions' })
    expect(save).toBeDisabled() // nothing changed yet
    await userEvent.click(t.getByRole('checkbox', { name: 'Manage users · Receptionist' }))
    expect(save).toBeEnabled()
    await userEvent.click(save)
    expect(await screen.findByText('Permissions saved.')).toBeInTheDocument()
    expect(callsTo(fetch, 'PUT', '/admin/roles/matrix')[0]?.body).toEqual([
      { role_id: 2, version: 3, permission_codes: ['admin.users.manage'] },
    ])
  })

  it('shows a 409 as a readable message and keeps the edits', async () => {
    adminApi(
      on('PUT', '/admin/roles/matrix', () =>
        json(409, { error: { code: 'last_administrator', message: 'This change would leave no one able to manage users and roles.' } }),
      ),
    )
    renderApp('/admin/users')
    const t = within(await screen.findByRole('table', { name: 'Permissions by role' }))
    await userEvent.click(t.getByRole('checkbox', { name: 'Manage users · Organisation admin' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save permissions' }))
    expect(await screen.findByText('This change would leave no one able to manage users and roles.')).toBeInTheDocument()
    expect(t.getByRole('checkbox', { name: 'Manage users · Organisation admin' })).not.toBeChecked()
    expect(screen.getByRole('button', { name: 'Save permissions' })).toBeEnabled()
  })

  it('sends the version each role was loaded at, even after the roles list refetches (correction F2)', async () => {
    let roles = ROLES
    const fetch = adminApi(
      on('GET', '/admin/roles', () => json(200, roles)),
      on('PUT', '/admin/roles/matrix', () => json(409, { error: { code: 'stale_record', message: 'This record was changed by someone else. Reload it and try again.' } })),
    )
    const { client } = renderApp('/admin/users')
    const t = within(await screen.findByRole('table', { name: 'Permissions by role' }))
    await userEvent.click(t.getByRole('checkbox', { name: 'Manage users · Receptionist' }))
    // Another administrator changes the Receptionist role; the list refetches during the edit.
    roles = [ROLES[0]!, { ...ROLES[1]!, permission_codes: ['admin.users.view'], version: 9 }]
    const before = callsTo(fetch, 'GET', '/admin/roles').length
    await client.invalidateQueries({ queryKey: ['admin', 'roles'] })
    await waitFor(() => expect(callsTo(fetch, 'GET', '/admin/roles').length).toBeGreaterThan(before))
    expect(t.getByRole('checkbox', { name: 'Manage users · Receptionist' })).toBeChecked()
    await userEvent.click(screen.getByRole('button', { name: 'Save permissions' }))
    expect(await screen.findByText('This record was changed by someone else. Reload it and try again.')).toBeInTheDocument()
    expect(callsTo(fetch, 'PUT', '/admin/roles/matrix')[0]?.body).toEqual([
      { role_id: 2, version: 3, permission_codes: ['admin.users.manage'] },
    ])
  })

  it('discards unsaved edits', async () => {
    adminApi()
    renderApp('/admin/users')
    const t = within(await screen.findByRole('table', { name: 'Permissions by role' }))
    const box = t.getByRole('checkbox', { name: 'View users and roles · Receptionist' })
    await userEvent.click(box)
    expect(box).toBeChecked()
    await userEvent.click(screen.getByRole('button', { name: 'Discard changes' }))
    expect(box).not.toBeChecked()
  })
})

describe('Branches and locations', () => {
  it('lists branches with kind and status, and filters them', async () => {
    adminApi()
    renderApp('/admin/locations')
    expect(await screen.findByRole('heading', { name: 'Branches and locations' })).toBeInTheDocument()
    await screen.findByRole('table', { name: 'Branches and locations' })
    expect(within(rowOf('Test Branch One')).getByText('Branch')).toBeInTheDocument()
    expect(within(rowOf('Test Branch Two')).getByText('Inactive')).toBeInTheDocument()
    const filters = screen.getByRole('group', { name: 'Filter' })
    expect(within(filters).queryByRole('button', { name: /Outside locations/ })).not.toBeInTheDocument()
    await userEvent.click(within(filters).getByRole('button', { name: /Inactive 1/ }))
    expect(inList('Test Branch One')).not.toBeInTheDocument()
    expect(inList('Test Branch Two')).toBeInTheDocument()
  })

  it('shows empty and error states', async () => {
    adminApi(on('GET', '/admin/branches', () => json(200, [])))
    renderApp('/admin/locations')
    expect(await screen.findByText('No branches yet')).toBeInTheDocument()
  })

  it('shows an error state', async () => {
    adminApi(on('GET', '/admin/branches', () => json(500, { error: { code: 'boom', message: 'Server problem.' } })))
    renderApp('/admin/locations')
    expect(await screen.findByText('This could not be loaded')).toBeInTheDocument()
  })

  it('offers outside locations only while they are switched on', async () => {
    adminApi(
      on('GET', '/admin/branches/options', () => json(200, { kinds: ['clinic', 'outside_location'], outside_enabled: true })),
    )
    renderApp('/admin/locations')
    await screen.findByText('Test Branch One')
    expect(within(screen.getByRole('group', { name: 'Filter' })).getByRole('button', { name: /Outside locations 0/ })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Add location' }))
    const kind = within(await screen.findByRole('dialog', { name: 'New branch or location' })).getByLabelText('Kind')
    expect(within(kind).getAllByRole('option').map((o) => (o as HTMLOptionElement).value)).toEqual(['clinic', 'outside_location'])
  })

  it('adds a branch with an idempotency key; the kind offers no outside location while switched off', async () => {
    const fetch = adminApi(on('POST', '/admin/branches', () => json(201, branch({ id: 13, code: 'TB3', name: 'Test Branch Three' }))))
    renderApp('/admin/locations')
    await screen.findByText('Test Branch One')
    await userEvent.click(screen.getByRole('button', { name: 'Add location' }))
    const d = within(await screen.findByRole('dialog', { name: 'New branch or location' }))
    expect(within(d.getByLabelText('Kind')).getAllByRole('option')).toHaveLength(1)
    await userEvent.type(d.getByLabelText(/Code/), 'TB3')
    await userEvent.type(d.getByLabelText(/^Name/), 'Test Branch Three')
    await userEvent.type(d.getByLabelText(/GSTIN/), '32ABCDE1234F1Z5')
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    const [call] = callsTo(fetch, 'POST', '/admin/branches')
    expect(call?.body).toEqual({
      code: 'TB3', name: 'Test Branch Three', kind: 'clinic', address: null, gstin: '32ABCDE1234F1Z5', phone: null, email: null,
    })
    expect(call?.headers['Idempotency-Key']).toBeTruthy()
  })

  it('edits and deactivates a branch with its version; the code cannot change', async () => {
    const fetch = adminApi(on('PATCH', '/admin/branches/11', () => json(200, branch({ id: 11, is_active: false, version: 3 }))))
    renderApp('/admin/locations')
    await screen.findByText('Test Branch One')
    await userEvent.click(screen.getByRole('button', { name: 'Edit Test Branch One' }))
    const d = within(await screen.findByRole('dialog', { name: 'Edit location · Test Branch One' }))
    expect(d.getByLabelText(/Code/)).toHaveAttribute('readonly')
    await userEvent.click(d.getByRole('checkbox', { name: /Active/ }))
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/admin/branches/11')).toHaveLength(1))
    expect(callsTo(fetch, 'PATCH', '/admin/branches/11')[0]?.body).toMatchObject({ is_active: false, version: 2 })
  })

  it('lists and adds the departments of a branch', async () => {
    const fetch = adminApi(
      on('POST', '/admin/branches/11/departments', () => json(201, { id: 32, branch_id: 11, code: 'TD2', name: 'Second Test Department', is_active: true, version: 1 })),
    )
    renderApp('/admin/locations')
    await screen.findByText('Test Branch One')
    await userEvent.click(screen.getByRole('button', { name: 'Departments of Test Branch One' }))
    const d = within(await screen.findByRole('dialog', { name: 'Departments · Test Branch One' }))
    expect(await d.findByText('Test Department')).toBeInTheDocument()
    await userEvent.type(d.getByLabelText(/Department code/), 'TD2')
    await userEvent.type(d.getByLabelText(/Department name/), 'Second Test Department')
    await userEvent.click(d.getByRole('button', { name: 'Add department' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/branches/11/departments')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/admin/branches/11/departments')[0]?.body).toEqual({ code: 'TD2', name: 'Second Test Department' })
  })

  it('shows the licence warning when active branches exceed the licence', async () => {
    adminApi(on('GET', '/admin/licence-status', () => json(200, { ...LICENCE_OK, branches_active: 6, over_branches: true })))
    renderApp('/admin/locations')
    expect(await screen.findByText(/6 active branches and locations; the licence allows 5\./)).toBeInTheDocument()
  })

  it('hides add and edit from a user who may only view', async () => {
    fakeFetch(
      signedIn(['admin.branches.view']),
      on('GET', '/admin/branches', () => json(200, BRANCHES)),
      on('GET', '/admin/branches/options', () => json(200, { kinds: ['clinic'], outside_enabled: false })),
      on('GET', '/admin/licence-status', () => json(200, LICENCE_OK)),
      on('GET', '/admin/branches/11/departments', () => json(200, DEPARTMENTS)),
    )
    renderApp('/admin/locations')
    await screen.findByText('Test Branch One')
    expect(screen.queryByRole('button', { name: 'Add location' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Edit / })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Departments of Test Branch One' }))
    const d = within(await screen.findByRole('dialog', { name: 'Departments · Test Branch One' }))
    expect(await d.findByText('Test Department')).toBeInTheDocument()
    expect(d.queryByRole('button', { name: 'Add department' })).not.toBeInTheDocument()
  })
})

// F-14-T6 (decision 13): the State field on the branch form, which decides the GST split of supplier invoices.
const STATES = {
  items: [
    { id: 5, version: 1, is_active: true, locked: false, system_code: null, values: { name: 'Test State A', gst_state_code: '32' } },
    { id: 6, version: 1, is_active: true, locked: false, system_code: null, values: { name: 'Test State B', gst_state_code: '33' } },
  ],
  total: 2,
}
const statesRoute = (): Route => (url, init) =>
  (init.method ?? 'GET') === 'GET' && url.startsWith('/api/v1/admin/masters/states?') ? json(200, STATES) : undefined

describe('Branches and locations: the State field', () => {
  it('offers the active states and sends the chosen one with the version', async () => {
    const fetch = fakeFetch(
      on('PATCH', '/admin/branches/11', () => json(200, branch({ id: 11, state_id: 6, version: 3 }))),
      statesRoute(),
      signedIn([...ALL_ADMIN, 'masters.view']),
      on('GET', '/admin/branches', () => json(200, BRANCHES)),
      on('GET', '/admin/branches/options', () => json(200, { kinds: ['clinic'], outside_enabled: false })),
      on('GET', '/admin/licence-status', () => json(200, LICENCE_OK)),
    )
    renderApp('/admin/locations')
    await screen.findByText('Test Branch One')
    await userEvent.click(screen.getByRole('button', { name: 'Edit Test Branch One' }))
    const d = within(await screen.findByRole('dialog', { name: 'Edit location · Test Branch One' }))
    const state = await d.findByLabelText(/^State/)
    await waitFor(() => expect(within(state).getAllByRole('option').map((o) => o.textContent)).toEqual(['—', 'Test State A', 'Test State B']))
    await userEvent.selectOptions(state, 'Test State B')
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/admin/branches/11')).toHaveLength(1))
    expect(callsTo(fetch, 'PATCH', '/admin/branches/11')[0]?.body).toMatchObject({ state_id: 6, version: 2 })
  })

  it('shows the branch\'s current state and sends it with a new branch only when chosen', async () => {
    const fetch = fakeFetch(
      on('POST', '/admin/branches', () => json(201, branch({ id: 13, code: 'TB3', name: 'Test Branch Three', state_id: 5 }))),
      statesRoute(),
      signedIn([...ALL_ADMIN, 'masters.view']),
      on('GET', '/admin/branches', () => json(200, [branch({ id: 11, code: 'TB1', name: 'Test Branch One', state_id: 5, version: 2 })])),
      on('GET', '/admin/branches/options', () => json(200, { kinds: ['clinic'], outside_enabled: false })),
      on('GET', '/admin/licence-status', () => json(200, LICENCE_OK)),
    )
    renderApp('/admin/locations')
    await screen.findByText('Test Branch One')
    await userEvent.click(screen.getByRole('button', { name: 'Edit Test Branch One' }))
    const edit = within(await screen.findByRole('dialog', { name: 'Edit location · Test Branch One' }))
    await waitFor(() => expect(edit.getByLabelText(/^State/)).toHaveDisplayValue('Test State A'))
    await userEvent.click(edit.getByRole('button', { name: 'Cancel' }))
    await userEvent.click(screen.getByRole('button', { name: 'Add location' }))
    const d = within(await screen.findByRole('dialog', { name: 'New branch or location' }))
    await userEvent.type(d.getByLabelText(/Code/), 'TB3')
    await userEvent.type(d.getByLabelText(/^Name/), 'Test Branch Three')
    await waitFor(() => expect(d.getByLabelText(/^State/)).toBeEnabled())
    await userEvent.selectOptions(d.getByLabelText(/^State/), 'Test State A')
    await userEvent.click(d.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/admin/branches')).toHaveLength(1))
    expect(callsTo(fetch, 'POST', '/admin/branches')[0]?.body).toMatchObject({ code: 'TB3', state_id: 5 })
  })

  it('says where states come from when the user may not view the masters', async () => {
    adminApi()
    renderApp('/admin/locations')
    await screen.findByText('Test Branch One')
    await userEvent.click(screen.getByRole('button', { name: 'Edit Test Branch One' }))
    const d = within(await screen.findByRole('dialog', { name: 'Edit location · Test Branch One' }))
    expect(d.getByText(/States are listed for users who may view Masters/)).toBeInTheDocument()
  })
})
