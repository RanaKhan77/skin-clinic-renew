import { expect, test, type Browser, type Page } from '@playwright/test'

// F-10-T5 (Master PRD F-10-T04; PRD #62 req. 6, 11, 13, 14, 22; AC-TRT-02): treatment journeys at desktop
// width, with screenshots for the sign-off beside the prototype's patient profile journey cards and
// booking dialog. Tablet runs in the later pass and mobile web is paused (Product Owner decision
// 7744215012 on #11).
//
// Needs the lane's invented data (seed: a doctor, a receptionist and a procedure-staff user with one
// invented password in E2E_PASSWORD; the doctor linked to "Dr Invented Asha", who works all day; two
// treatment categories with a treatment each; an appointment type that needs a journey and counts as a
// session; and the invented patient "Invented Jaya Journeys"). A run starts two journeys and discontinues
// both at the end, so nothing stays Active.

const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)
const DOCTOR_LOGIN = process.env.E2E_DOCTOR ?? 'e2ea.doctor'
const RECEPTION_LOGIN = process.env.E2E_RECEPTION ?? 'e2ea.reception'
const PROCEDURE_LOGIN = process.env.E2E_PROCEDURE ?? 'e2ea.proc'
const PATIENT = 'Invented Jaya Journeys'
const DOCTOR = 'Dr Invented Asha'
const SESSION_TYPE = 'Invented Treatment Session'

test.skip(!PASSWORD, 'Set E2E_PASSWORD (and the seeded users) for the journeys test')

async function shot(page: Page, name: string, project: string) {
  if (!SHOTS) return
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: `${SHOTS}/${project}-journeys-${name}.png`, fullPage: true })
}

async function signedIn(browser: Browser, login: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage()
  await page.goto('/sign-in')
  await page.getByLabel(/Username or mobile/).fill(login)
  await page.getByLabel(/Password/).fill(PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: /Welcome/ })).toBeVisible({ timeout: 15_000 })
  return page
}

async function openPatientPanel(page: Page) {
  await page.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Register / search' }).click()
  await page.getByRole('searchbox', { name: /Name, mobile or patient ID/ }).fill('Invented Jaya')
  await page.getByRole('button', { name: `Details of ${PATIENT}` }).click()
  const section = page.getByRole('region', { name: 'Journeys' })
  await expect(section).toBeVisible()
  return section
}

/** The first Active journey card of a treatment (earlier runs leave only closed ones). */
const activeCard = (section: ReturnType<Page['getByRole']>, treatment: string) =>
  section.getByRole('button', { name: new RegExp(`^Open ${treatment}`) }).filter({ hasText: 'Active' }).first()

/** Chooses the journey of a treatment in the booking dialog's Journey field. */
async function pickJourney(journey: ReturnType<Page['getByLabel']>, treatment: string) {
  const label = await journey.locator('option', { hasText: treatment }).first().textContent()
  await journey.selectOption({ label: label ?? treatment })
}

async function bookToday(page: Page, mode: 'Book' | 'Book and arrive', withJourney: boolean) {
  const free = page.getByRole('grid', { name: 'Day view' }).getByRole('button', { name: new RegExp(`^Book ${DOCTOR} at `) })
  await free.first().waitFor({ timeout: 10_000 })
  await free.first().click()
  const dialog = page.getByRole('dialog', { name: 'Book appointment' })
  await dialog.getByRole('searchbox', { name: 'Find a patient' }).fill('Invented Jaya')
  await dialog.getByRole('button', { name: `Choose ${PATIENT}` }).click()
  await dialog.getByLabel('Type').selectOption({ label: SESSION_TYPE })
  const journey = dialog.getByLabel(/Journey/)
  await expect(journey).toBeVisible()
  if (withJourney) await pickJourney(journey, 'Invented Glow Facial')
  return { dialog, journey, submit: () => dialog.getByRole('button', { name: mode, exact: true }).click() }
}

test('journeys: start, book with the picker, arrive, complete a session, close with a Scheduled appointment, reopen', async ({ browser }, info) => {
  const project = info.project.name

  // The doctor starts two journeys from the patient panel.
  const doctor = await signedIn(browser, DOCTOR_LOGIN)
  await test.step('the doctor starts two invented journeys for one patient', async () => {
    const section = await openPatientPanel(doctor)
    for (const [category, treatment, sessions] of [
      ['Invented Facials', 'Invented Glow Facial', '6'],
      ['Invented Hair Care', 'Invented Hair Therapy', '4'],
    ] as const) {
      await section.getByRole('button', { name: 'Start journey' }).click()
      const dialog = doctor.getByRole('dialog', { name: 'Start journey' })
      await dialog.getByLabel(/Category/).selectOption({ label: category })
      await dialog.getByLabel(/^Treatment/).selectOption({ label: treatment })
      await dialog.getByLabel(/Planned sessions/).fill(sessions)
      if (treatment === 'Invented Glow Facial') await shot(doctor, '1-start-dialog', project)
      await dialog.getByRole('button', { name: 'Start journey' }).click()
      await expect(dialog).toBeHidden()
      await expect(activeCard(section, treatment)).toBeVisible()
    }
    await expect(activeCard(section, 'Invented Glow Facial')).toContainText('0 of 6 sessions')
    await expect(activeCard(section, 'Invented Hair Therapy')).toContainText('0 of 4 sessions')
    await shot(doctor, '2-patient-journey-cards', project)
  })

  // Reception books with the picker, is refused without it, and marks the arrival.
  const reception = await signedIn(browser, RECEPTION_LOGIN)
  await test.step('reception: the booking needs the journey; then books and arrives, and books a later session', async () => {
    await reception.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Appointments' }).click()
    await expect(reception.getByRole('heading', { name: 'Appointments' })).toBeVisible()
    const first = await bookToday(reception, 'Book and arrive', false)
    await expect(first.journey).toHaveAttribute('aria-required', 'true')
    await first.submit()
    await expect(first.dialog.getByText("Choose the patient's treatment journey for this appointment type.")).toBeVisible()
    await shot(reception, '3-booking-needs-journey', project)
    await pickJourney(first.journey, 'Invented Glow Facial')
    await first.submit()
    const slip = reception.getByRole('dialog', { name: 'OP slip' })
    await expect(slip).toContainText('OP')
    await slip.getByRole('button', { name: 'Done' }).click()
    // A second session, booked for later and left Scheduled.
    const second = await bookToday(reception, 'Book', true)
    await second.submit()
    await expect(reception.getByText(/booked for/)).toBeVisible()
  })

  await test.step('reception sees the journey: attended, awaiting completion, and no Close button', async () => {
    const section = await openPatientPanel(reception)
    const card = activeCard(section, 'Invented Glow Facial')
    await expect(card).toContainText('0 of 6 sessions')
    await expect(card).toContainText('1 attended, awaiting completion')
    await card.click()
    await expect(reception.getByRole('heading', { name: 'Invented Glow Facial' })).toBeVisible()
    for (const name of ['Complete', 'Discontinue', 'Reopen', 'Edit', 'Put on hold', 'Record a session']) {
      await expect(reception.getByRole('button', { name, exact: true })).toHaveCount(0)
    }
    await expect(reception.getByRole('table', { name: 'Sessions' })).toHaveCount(0)
    await expect(reception.getByRole('region', { name: 'Notes' })).toHaveCount(0)
    await shot(reception, '4-journey-view-reception', project)
    await reception.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Treatments' }).click()
    await expect(reception.getByRole('table', { name: 'Treatments' })).toBeVisible()
    await shot(reception, '5-treatments-list', project)
  })

  // Procedure staff mark the attended session completed.
  const procedure = await signedIn(browser, PROCEDURE_LOGIN)
  await test.step('procedure staff mark the session completed: 1 of 6 sessions and Session 1', async () => {
    await procedure.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Treatments' }).click()
    await procedure.getByRole('searchbox').fill('Invented Jaya')
    await procedure.getByRole('link', { name: 'Invented Glow Facial' }).first().click()
    const sessions = procedure.getByRole('table', { name: 'Sessions' })
    await sessions.getByRole('button', { name: 'Mark completed' }).click()
    await procedure.getByRole('dialog', { name: 'Mark session completed' }).getByRole('button', { name: 'Mark completed' }).click()
    await expect(sessions.getByText('Session 1')).toBeVisible()
    await expect(procedure.getByText('1 of 6 sessions')).toBeVisible()
    await shot(procedure, '6-journey-view-sessions', project)
  })

  // The doctor closes one journey with a Scheduled appointment listed, reopens it, and discontinues both.
  await test.step('the doctor completes the journey with a Scheduled appointment listed, then reopens it', async () => {
    const section = await openPatientPanel(doctor)
    await activeCard(section, 'Invented Glow Facial').click()
    await doctor.getByRole('button', { name: 'Complete', exact: true }).click()
    const dialog = doctor.getByRole('dialog', { name: 'Complete journey' })
    await expect(dialog.getByRole('table', { name: 'Scheduled appointments' })).toBeVisible()
    await expect(dialog.getByText(/These appointments stay booked/)).toBeVisible()
    await dialog.getByLabel(/Outcome notes/).fill('Invented outcome: course finished')
    await shot(doctor, '7-complete-dialog', project)
    await dialog.getByRole('button', { name: 'Complete journey' }).click()
    await expect(doctor.getByText('Journey completed.')).toBeVisible()
    await expect(doctor.getByRole('button', { name: 'Reopen' })).toBeVisible()
    await doctor.getByRole('button', { name: 'Reopen' }).click()
    const reopen = doctor.getByRole('dialog', { name: 'Reopen journey' })
    await reopen.getByLabel(/Reason/).fill('Invented reason: more sessions needed')
    await reopen.getByRole('button', { name: 'Reopen journey' }).click()
    await expect(doctor.getByText('Journey reopened.')).toBeVisible()
    await expect(doctor.getByRole('button', { name: 'Complete', exact: true })).toBeVisible()
    await shot(doctor, '8-journey-view-doctor', project)
  })

  await test.step('clean up: discontinue both journeys', async () => {
    for (const treatment of ['Invented Glow Facial', 'Invented Hair Therapy']) {
      const section = await openPatientPanel(doctor)
      await activeCard(section, treatment).click()
      await doctor.getByRole('button', { name: 'Discontinue', exact: true }).click()
      const dialog = doctor.getByRole('dialog', { name: 'Discontinue journey' })
      await dialog.getByLabel(/Outcome notes/).fill('Invented outcome: test finished')
      await dialog.getByRole('button', { name: 'Discontinue journey' }).click()
      await expect(doctor.getByText('Journey discontinued.')).toBeVisible()
    }
  })
})
