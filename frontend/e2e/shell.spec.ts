import { expect, test, type Page } from '@playwright/test'

const LOGIN = process.env.E2E_LOGIN
const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)

test.skip(!LOGIN || !PASSWORD, 'Set E2E_LOGIN and E2E_PASSWORD for a test account')

async function shot(page: Page, name: string, project: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${project}-${name}.png`, fullPage: true })
}

async function noSideways(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow, 'page must not scroll sideways').toBeLessThanOrEqual(0)
}

test('sign in, shell, gallery and sign out', async ({ page }, info) => {
  const project = info.project.name
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await noSideways(page)
  await shot(page, '1-sign-in', project)

  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('Enter your password')).toBeVisible()
  await shot(page, '2-sign-in-errors', project)

  await page.getByLabel(/Username or mobile/).fill(LOGIN!)
  await page.getByLabel(/Password/).fill(PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  // The first password check on a cold server can take several seconds.
  await expect(page.getByRole('heading', { name: /Welcome/ })).toBeVisible({ timeout: 15_000 })
  await noSideways(page)

  const menu = page.getByRole('navigation', { name: 'Main menu' })
  if (project === 'mobile') {
    await expect(menu).toBeHidden()
    await shot(page, '3-home', project)
    const menuButton = page.getByRole('button', { name: 'Menu' })
    await expect(page.getByLabel('Branch')).toBeVisible() // the picker keeps its name on mobile
    await menuButton.click()
    await expect(menu).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(menu).toBeHidden()
    await expect(menuButton).toBeFocused()
    await menuButton.click()
    await expect(menu).toBeVisible()
    await shot(page, '4-menu-open', project)
  } else {
    await expect(menu).toBeVisible()
    await shot(page, '3-home', project)
  }

  await menu.getByRole('link', { name: 'UI gallery' }).click()
  await expect(page.getByRole('heading', { name: 'UI gallery' })).toBeVisible()
  await noSideways(page)
  await shot(page, '5-gallery', project)

  // A reload keeps the session through the refresh cookie (the token itself is only in memory).
  await page.reload()
  await expect(page.getByRole('heading', { name: 'UI gallery' })).toBeVisible()

  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
})

test('keyboard reaches sign-in controls in order', async ({ page }) => {
  await page.goto('/sign-in')
  await expect(page.getByLabel(/Username or mobile/)).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.getByLabel(/Password/)).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeFocused()
})
