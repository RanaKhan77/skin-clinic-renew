import { expect, test, type Locator, type Page } from '@playwright/test'

// F-16 screens (Master PRD F-16-T04; Product Owner decision 7910169204 on #106, scope 7): Reception > Follow-ups at desktop
// width, with screenshots for the sign-off beside the prototype's follow-ups page. Tablet runs in the later pass and mobile
// web is paused (Product Owner decision 7744215012 on #11).
//
// Needs the lane's invented data (organisation E2E16: users e2e16.reception and e2e16.doctor with one invented password in
// E2E_PASSWORD; follow-ups "Invented E2E call", "Invented E2E book" and "Invented E2E close"; a missed appointment; journeys
// with sessions left). A run logs a call, books from a follow-up (it becomes Booked), cancels the booking (it returns),
// closes and reopens with reasons, and a doctor adds one from the journey page.

const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS
const RECEPTION = process.env.E2E_RECEPTION ?? 'e2e16.reception'
const JOURNEY = process.env.E2E_JOURNEY ?? '1'
const DOCTOR = process.env.E2E_DOCTOR ?? 'e2e16.doctor'

test.skip(!PASSWORD, 'Set E2E_PASSWORD (and the seeded users) for the follow-ups test')

async function shot(page: Page, name: string, project: string) {
  if (!SHOTS) return
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: `${SHOTS}/${project}-followups-${name}.png`, fullPage: true })
}

async function signIn(page: Page, login: string) {
  await page.goto('/sign-in')
  await page.getByLabel(/Username or mobile/).fill(login)
  await page.getByLabel(/Password/).fill(PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: /Welcome/ })).toBeVisible({ timeout: 15_000 })
}

const rowOf = (scope: Page | Locator, text: string) => scope.getByRole('row').filter({ hasText: text })

test('follow-ups: log a call, book from a follow-up, cancel the booking, close and reopen with reasons', async ({ page }, info) => {
  test.setTimeout(90_000)
  const project = info.project.name
  await signIn(page, RECEPTION)
  await page.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Follow-ups', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Follow-ups' })).toBeVisible()
  await expect(rowOf(page, 'Invented E2E call')).toBeVisible()
  await shot(page, 'due', project)

  // Log a call on a follow-up.
  const call = rowOf(page, 'Invented E2E call')
  await call.getByRole('button', { name: /^Log call/ }).click()
  let dialog = page.getByRole('dialog')
  await dialog.getByLabel(/^Outcome/).selectOption({ label: 'No answer' })
  await dialog.getByLabel('Note').fill('Invented: phone was off')
  await shot(page, 'log-call', project)
  await dialog.getByRole('button', { name: 'Save call' }).click()
  await expect(page.getByText(/^Call saved for/)).toBeVisible()
  await expect(rowOf(page, 'Invented E2E call')).toContainText('No answer')

  // Book from a follow-up: it becomes Booked and leaves the Due list.
  await rowOf(page, 'Invented E2E book').getByRole('button', { name: /^Book / }).click()
  dialog = page.getByRole('dialog', { name: 'Book appointment' })
  await expect(dialog.getByText(/Invented E2E book/)).toBeVisible()
  await expect(dialog.getByRole('region', { name: 'Coming appointments' })).toBeVisible()
  await dialog.getByLabel('Doctor').selectOption({ index: 1 })
  // The first day in the next two weeks on which the doctor has a free time.
  const time = dialog.getByLabel('Time')
  let day = ''
  for (let ahead = 1; ahead <= 14 && !day; ahead++) {
    const candidate = new Date(Date.now() + ahead * 86_400_000).toISOString().slice(0, 10)
    await dialog.getByLabel('Date').fill(candidate)
    await page.waitForTimeout(400)
    if ((await time.locator('option:not([disabled]):not([value=""])').count()) > 0) day = candidate
  }
  expect(day).not.toBe('')
  await time.selectOption(await time.locator('option:not([disabled]):not([value=""])').first().getAttribute('value') ?? '')
  await shot(page, 'book', project)
  await dialog.getByRole('button', { name: 'Book', exact: true }).click()
  await expect(page.getByText(/booked for/)).toBeVisible()
  await expect(rowOf(page, 'Invented E2E book')).toHaveCount(0)

  // The booked follow-up shows Booked on its treatment journey, and its appointment carries the Follow-up marker.
  await page.goto(`/reception/treatments/${JOURNEY}`)
  const section = page.getByRole('region', { name: 'Follow-ups' })
  await expect(rowOf(section, 'Invented E2E book')).toContainText('Booked')
  await shot(page, 'journey', project)
  await page.goto('/reception/appointments')
  await page.getByLabel('Date').fill(day)
  const booked = page.getByRole('button', { name: /^Appointment .*Scheduled/ }).filter({ hasText: 'Follow-up' })
  await expect(booked).toHaveCount(1)
  await shot(page, 'appointment-marker', project)

  // Cancel the booking: the follow-up returns to the list.
  await booked.click()
  dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Cancel appointment' }).click()
  await dialog.getByLabel(/^Reason/).fill('Invented: patient asked to cancel')
  await dialog.getByRole('button', { name: 'Cancel this appointment' }).click()
  await expect(page.getByText('Appointment cancelled.')).toBeVisible()
  await page.goto('/reception/followups')
  await expect(rowOf(page, 'Invented E2E book')).toBeVisible()

  // Close with a reason (a reason is needed), then reopen it from the journey page.
  await rowOf(page, 'Invented E2E close').getByRole('button', { name: /^Close / }).click()
  dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Close follow-up' }).click()
  await expect(dialog.getByText('Enter the reason for closing.')).toBeVisible()
  await dialog.getByLabel(/^Reason/).fill('Invented: booked at another clinic')
  await dialog.getByRole('button', { name: 'Close follow-up' }).click()
  await expect(page.getByText(/was closed\./)).toBeVisible()
  await expect(rowOf(page, 'Invented E2E close')).toHaveCount(0)
  await page.goto('/reception/followups?tab=closed')
  const closed = rowOf(page.getByRole('table', { name: 'Closed follow-ups' }), 'Invented E2E close')
  await expect(closed).toContainText('Invented: booked at another clinic')
  await shot(page, 'closed', project)
  await closed.getByRole('button', { name: /^Reopen / }).click()
  dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Reopen follow-up' }).click()
  await expect(dialog.getByText('Enter the reason for reopening.')).toBeVisible()
  await dialog.getByLabel(/^Reason/).fill('Invented: patient called back')
  await dialog.getByRole('button', { name: 'Reopen follow-up' }).click()
  await expect(page.getByText(/was reopened\./)).toBeVisible()
  await expect(rowOf(page, 'Invented E2E close')).toHaveCount(0)
  await page.getByRole('link', { name: /^Due/ }).click()
  await expect(rowOf(page, 'Invented E2E close')).toBeVisible()

  // The other lists.
  await page.getByRole('link', { name: /^Overdue/ }).click()
  await expect(page.getByRole('table', { name: 'Overdue follow-ups' })).toBeVisible()
  await shot(page, 'overdue', project)
  await page.getByRole('link', { name: /^Missed appointments/ }).click()
  await expect(page.getByRole('table', { name: 'Missed appointments' })).toBeVisible()
  await shot(page, 'missed', project)
  await page.getByRole('link', { name: /^Sessions not booked/ }).click()
  await expect(page.getByRole('table', { name: 'Sessions not booked' })).toBeVisible()
  await shot(page, 'sessions', project)
  await page.getByRole('button', { name: 'Add follow-up' }).click()
  await shot(page, 'add', project)
})

test('follow-ups: a doctor adds a follow-up from the treatment journey page', async ({ page }, info) => {
  const project = info.project.name
  await signIn(page, DOCTOR)
  await page.goto(`/reception/treatments/${JOURNEY}`)
  const section = page.getByRole('region', { name: 'Follow-ups' })
  await expect(section).toBeVisible()
  await section.getByRole('button', { name: 'Add follow-up' }).click()
  const dialog = page.getByRole('dialog', { name: 'Add follow-up' })
  await dialog.getByLabel(/^What it is for/).fill('Invented: doctor review')
  const due = new Date(Date.now() + 14 * 86_400_000).toISOString().slice(0, 10)
  await dialog.getByLabel(/^Due on/).fill(due)
  await dialog.getByRole('button', { name: 'Add follow-up' }).click()
  await expect(page.getByText(/^Follow-up added for/)).toBeVisible()
  await expect(rowOf(section, 'Invented: doctor review')).toBeVisible()
  await shot(page, 'doctor-journey', project)
})
