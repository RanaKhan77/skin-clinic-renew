import { expect, test, type Page } from '@playwright/test'

// F-02-T05: Admin › Users and roles and Admin › Branches and locations at the three widths, with
// screenshots for the sign-off beside the prototype. Read-only: dialogs are opened and cancelled,
// matrix edits are discarded, so a run leaves the database as it found it. Needs an account
// holding the admin permissions (invented data only). One sign-in per width: the server allows
// a limited number of sign-in attempts a minute, shared with shell.spec.ts.

const LOGIN = process.env.E2E_LOGIN
const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)

test.skip(!LOGIN || !PASSWORD, 'Set E2E_LOGIN and E2E_PASSWORD for a test account')

async function shot(page: Page, name: string, project: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${project}-admin-${name}.png`, fullPage: true })
}

async function noSideways(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow, 'page must not scroll sideways').toBeLessThanOrEqual(0)
}

async function signIn(page: Page) {
  await page.goto('/sign-in')
  await page.getByLabel(/Username or mobile/).fill(LOGIN!)
  await page.getByLabel(/Password/).fill(PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: /Welcome/ })).toBeVisible({ timeout: 15_000 })
}

async function openFromMenu(page: Page, project: string, label: string) {
  if (project === 'mobile') await page.getByRole('button', { name: 'Menu' }).click()
  const menu = page.getByRole('navigation', { name: 'Main menu' })
  await menu.getByRole('link', { name: label }).click()
}

test('admin screens: users and roles, branches and locations', async ({ page }, info) => {
  const project = info.project.name
  await signIn(page)
  await test.step('users and roles: list, filters, user form, permission editor', () => usersAndRoles(page, project))
  await test.step('branches and locations: list, filters, branch form, departments', () => branchesAndLocations(page, project))
  if (project !== 'mobile') await test.step('keyboard reaches the list controls in order', () => keyboard(page))
})

async function usersAndRoles(page: Page, project: string) {
  await openFromMenu(page, project, 'Users & roles')
  await expect(page.getByRole('heading', { name: 'Users and roles' })).toBeVisible()
  const users = page.getByRole('table', { name: 'Users' })
  await expect(users).toBeVisible()
  await expect(page.getByRole('table', { name: 'Permissions by role' })).toBeVisible()
  await noSideways(page)
  await shot(page, '1-users', project)

  // Filters: the Blocked chip, then back to All; the search narrows the list.
  const filters = page.getByRole('group', { name: 'Filter' })
  await filters.getByRole('button', { name: /^Blocked/ }).click()
  await expect(filters.getByRole('button', { name: /^Blocked/ })).toHaveAttribute('aria-pressed', 'true')
  await filters.getByRole('button', { name: /^All/ }).click()
  const search = page.getByRole('searchbox', { name: 'Search name, mobile or role' })
  await search.fill('zzz-no-such-user')
  await expect(users.getByText('Nothing matches')).toBeVisible()
  await search.fill('')

  // The user form opens with the focus inside, and Escape closes it.
  await page.getByRole('button', { name: 'Add user' }).click()
  const dialog = page.getByRole('dialog', { name: 'New user' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByLabel(/Full name/)).toBeFocused()
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(dialog.getByText('Pick at least one role')).toBeVisible()
  await noSideways(page)
  await shot(page, '2-user-form', project)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()

  // The permission editor: a change enables Save; Discard puts it back (nothing is saved).
  const matrix = page.getByRole('table', { name: 'Permissions by role' })
  const save = page.getByRole('button', { name: 'Save permissions' })
  await expect(save).toBeDisabled()
  const box = matrix.getByRole('checkbox').first()
  const was = await box.isChecked()
  await box.click()
  await expect(save).toBeEnabled()
  await matrix.scrollIntoViewIfNeeded()
  await shot(page, '3-matrix-edited', project)
  await page.getByRole('button', { name: 'Discard changes' }).click()
  await expect(box).toBeChecked({ checked: was })
  await expect(save).toBeDisabled()
}

async function branchesAndLocations(page: Page, project: string) {
  await openFromMenu(page, project, 'Branches & locations')
  await expect(page.getByRole('heading', { name: 'Branches and locations' })).toBeVisible()
  const list = page.getByRole('table', { name: 'Branches and locations' })
  await expect(list).toBeVisible()
  await noSideways(page)
  await shot(page, '4-branches', project)

  const filters = page.getByRole('group', { name: 'Filter' })
  await filters.getByRole('button', { name: /^Inactive/ }).click()
  await expect(filters.getByRole('button', { name: /^Inactive/ })).toHaveAttribute('aria-pressed', 'true')
  await filters.getByRole('button', { name: /^All/ }).click()

  await page.getByRole('button', { name: 'Add location' }).click()
  const form = page.getByRole('dialog', { name: 'New branch or location' })
  await expect(form).toBeVisible()
  await noSideways(page)
  await shot(page, '5-branch-form', project)
  await form.getByRole('button', { name: 'Cancel' }).click()
  await expect(form).toBeHidden()

  await list.getByRole('button', { name: /^Departments of / }).first().click()
  const departments = page.getByRole('dialog', { name: /^Departments · / })
  await expect(departments).toBeVisible()
  await expect(departments.getByRole('table', { name: 'Departments' }).or(departments.getByText('No departments yet'))).toBeVisible()
  await shot(page, '6-departments', project)
  await departments.getByRole('button', { name: 'Done' }).click()
  await expect(departments).toBeHidden()
}

async function keyboard(page: Page) {
  const search = page.getByRole('searchbox', { name: 'Search locations' })
  await search.focus()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('group', { name: 'Filter' }).getByRole('button', { name: /^All/ })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('group', { name: 'Filter' }).getByRole('button', { name: /^All/ })).toHaveAttribute('aria-pressed', 'true')
}
