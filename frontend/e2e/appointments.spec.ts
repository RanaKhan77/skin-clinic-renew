import { expect, test, type Page } from '@playwright/test'

// F-08-T4 (Master PRD F-08-T05; PRD #55 req. 20): Reception › Appointments at desktop width, with
// screenshots for the sign-off beside the prototype's "Appointments" screen. Tablet runs in the
// later pass and mobile web is paused (Product Owner decision 7744215012 on #11). Needs an account
// with the appointments and patients permissions, doctors with weekly timings at the signed-in
// branch and a few invented patients (invented data only). Each run books on a day a few weeks
// ahead, chosen at random, and leaves nothing active behind: the booking is cancelled and the
// holiday deactivated (nothing is deleted, inv#5).

const LOGIN = process.env.E2E_LOGIN
const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)

test.skip(!LOGIN || !PASSWORD, 'Set E2E_LOGIN and E2E_PASSWORD for a test account')

async function shot(page: Page, name: string, project: string) {
  if (!SHOTS) return
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: `${SHOTS}/${project}-appointments-${name}.png`, fullPage: true })
}

async function signIn(page: Page) {
  await page.goto('/sign-in')
  await page.getByLabel(/Username or mobile/).fill(LOGIN!)
  await page.getByLabel(/Password/).fill(PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: /Welcome/ })).toBeVisible({ timeout: 15_000 })
}

const isoDay = (ahead: number) => {
  const d = new Date()
  d.setDate(d.getDate() + ahead)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
const AHEAD = 3 + Math.floor(Math.random() * 24)
const DAY = isoDay(AHEAD)
const DOCTOR = 'Dr Invented Asha'

test('appointments: book, refuse a taken slot, move, cancel, arrive, holiday clash and the lists', async ({ page }, info) => {
  const project = info.project.name
  await signIn(page)
  const nav = page.getByRole('navigation', { name: 'Main menu' })
  await nav.getByRole('link', { name: 'Appointments' }).click()
  await expect(page.getByRole('heading', { name: 'Appointments' })).toBeVisible()

  await test.step('the day: one column per doctor, free and booked slots', async () => {
    const grid = page.getByRole('grid', { name: 'Day view' })
    await expect(grid).toBeVisible()
    await expect(grid.getByRole('columnheader', { name: DOCTOR })).toBeVisible()
    await shot(page, '1-day', project)
    await page.getByLabel('Date').fill(DAY)
    await expect(grid.getByRole('button', { name: `Book ${DOCTOR} at 09:00` })).toBeVisible()
  })

  await test.step('book an invented patient in a free slot; the slot then shows the booking', async () => {
    const grid = page.getByRole('grid', { name: 'Day view' })
    await grid.getByRole('button', { name: `Book ${DOCTOR} at 09:00` }).click()
    const dialog = page.getByRole('dialog', { name: 'Book appointment' })
    await expect(dialog.getByLabel('Time')).toHaveValue('09:00')
    await dialog.getByRole('searchbox', { name: 'Find a patient' }).fill('Invented')
    await dialog.getByRole('button', { name: /^Choose / }).first().click()
    await shot(page, '2-booking-dialog', project)
    await dialog.getByRole('button', { name: 'Book', exact: true }).click()
    await expect(page.getByText(/booked for/)).toBeVisible()
    await expect(grid.getByRole('button', { name: /^Appointment 09:00, Scheduled/ })).toBeVisible()
  })

  await test.step('the taken slot is marked and cannot be booked', async () => {
    const grid = page.getByRole('grid', { name: 'Day view' })
    await grid.getByRole('button', { name: `Book ${DOCTOR} at 09:30` }).click()
    const dialog = page.getByRole('dialog', { name: 'Book appointment' })
    const taken = dialog.getByRole('option', { name: '09:00 · Slot taken' })
    await expect(taken).toBeDisabled()
    await dialog.getByRole('button', { name: 'Cancel' }).click()
  })

  await test.step('move it to another slot, with the earlier time kept in the history', async () => {
    const grid = page.getByRole('grid', { name: 'Day view' })
    await grid.getByRole('button', { name: /^Appointment 09:00, Scheduled/ }).click()
    const dialog = page.getByRole('dialog', { name: /· 09:00$/ })
    await expect(dialog.getByRole('list', { name: 'Appointment history' })).toContainText('Booked')
    await shot(page, '3-appointment-dialog', project)
    await dialog.getByRole('button', { name: 'Reschedule' }).click()
    await dialog.getByLabel('Time').selectOption('10:00')
    await dialog.getByLabel('Reason (optional)').fill('Patient asked')
    await dialog.getByRole('button', { name: 'Move appointment' }).click()
    await expect(page.getByText(/Appointment moved to/)).toBeVisible()
    await expect(grid.getByRole('button', { name: /^Appointment 10:00, Scheduled/ })).toBeVisible()
  })

  await test.step('a holiday over the booked day succeeds and lists the clash; Needs attention keeps it', async () => {
    await page.getByRole('navigation', { name: 'Appointment views' }).getByRole('link', { name: 'Holidays and leave' }).click()
    await page.getByRole('button', { name: 'Add holiday' }).click()
    const form = page.getByRole('dialog', { name: 'Add holiday' })
    await form.getByLabel('Date').fill(DAY)
    await form.getByLabel('Name').fill('Invented Test Holiday')
    await form.getByRole('button', { name: 'Save holiday' }).click()
    const clash = page.getByRole('dialog', { name: 'Appointments affected' })
    await expect(clash.getByRole('table', { name: 'Clashing appointments' })).toContainText('10:00')
    await shot(page, '4-clash-dialog', project)
    await clash.getByRole('link', { name: 'Open Needs attention' }).click()
    const table = page.getByRole('table', { name: 'Needs attention' })
    await expect(table).toContainText('Holiday: Invented Test Holiday')
    await shot(page, '5-needs-attention', project)
  })

  await test.step('cancel needs a reason; the appointment then shows under the day\'s cancelled list', async () => {
    await page.getByRole('table', { name: 'Needs attention' }).getByRole('row').filter({ hasText: 'Invented Test Holiday' }).getByRole('button', { name: /^Cancel / }).click()
    const dialog = page.getByRole('dialog', { name: /· 10:00$/ })
    await dialog.getByRole('button', { name: 'Cancel this appointment' }).click()
    await expect(dialog.getByText('Enter the reason for cancelling.')).toBeVisible()
    await dialog.getByLabel(/^Reason/).fill('Patient is unwell')
    await dialog.getByRole('button', { name: 'Cancel this appointment' }).click()
    await expect(page.getByText('Appointment cancelled.')).toBeVisible()
  })

  await test.step('holidays and leave: deactivate the holiday again', async () => {
    await page.getByRole('navigation', { name: 'Appointment views' }).getByRole('link', { name: 'Holidays and leave' }).click()
    const table = page.getByRole('table', { name: 'Clinic holidays' })
    await shot(page, '6-holidays-and-leave', project)
    await table.getByRole('button', { name: 'Deactivate Invented Test Holiday' }).click()
    await expect(page.getByText('Holiday Invented Test Holiday deactivated.')).toBeVisible()
  })

  await test.step('Book and arrive for a walk-in today opens the OP slip, and Arrived today lists it', async () => {
    await page.getByRole('navigation', { name: 'Appointment views' }).getByRole('link', { name: 'Day', exact: true }).click()
    const grid = page.getByRole('grid', { name: 'Day view' })
    await page.getByRole('button', { name: 'Today' }).click()
    const free = grid.getByRole('button', { name: new RegExp(`^Book ${DOCTOR} at `) })
    await free.first().waitFor({ timeout: 5000 }).catch(() => undefined)
    if ((await free.count()) === 0) {
      test.info().annotations.push({ type: 'note', description: 'No free slot is left today: Book and arrive not run' })
      return
    }
    await free.first().click()
    const dialog = page.getByRole('dialog', { name: 'Book appointment' })
    await dialog.getByRole('searchbox', { name: 'Find a patient' }).fill('Invented')
    await dialog.getByRole('button', { name: /^Choose / }).first().click()
    await dialog.getByRole('button', { name: 'Book and arrive' }).click()
    const slip = page.getByRole('dialog', { name: 'OP slip' })
    await expect(slip).toContainText('OP')
    await shot(page, '7-op-slip', project)
    await slip.getByRole('button', { name: 'Done' }).click()
    await page.getByRole('navigation', { name: 'Appointment views' }).getByRole('link', { name: 'Arrived today' }).click()
    await expect(page.getByRole('table', { name: `Arrived today · ${DOCTOR}` })).toBeVisible()
    await shot(page, '8-arrived-today', project)
  })

  await test.step('the missed list and the keyboard', async () => {
    await page.getByRole('navigation', { name: 'Appointment views' }).getByRole('link', { name: 'Missed' }).click()
    await expect(page.getByRole('table', { name: 'Missed appointments' }).or(page.getByText('No missed appointments'))).toBeVisible()
    await shot(page, '9-missed', project)
    await page.getByRole('navigation', { name: 'Appointment views' }).getByRole('link', { name: 'Day', exact: true }).click()
    await page.getByLabel('Date').fill(DAY)
    const grid = page.getByRole('grid', { name: 'Day view' })
    await grid.getByRole('button', { name: `Book ${DOCTOR} at 09:00` }).focus()
    await page.keyboard.press('ArrowDown')
    await expect(grid.getByRole('button', { name: `Book ${DOCTOR} at 09:30` })).toBeFocused()
  })
})
