import { expect, test, type Browser, type Page } from '@playwright/test'

// F-09-T6 (Master PRD F-09-T06; PRD #78 req. 1 to 12, 15; AC-CON-02 to AC-CON-04, AC-VOI-01): the doctor's consultation at
// desktop width, with screenshots for the sign-off beside the prototype's "My patients" and "Consultation" pages. Tablet runs
// in the later pass and mobile web is paused (Product Owner decision 7744215012 on #11).
//
// Needs the lane's invented data (seed: an administrator, a doctor user linked to "Dr Invented Asha" and a receptionist with
// one invented password in E2E_PASSWORD; invented masters; the invented patient "Invented Kiran Consult" who has an Active
// journey of "Dr Invented Bimal"; three of Dr Invented Asha's patients already in today's queue). The test is not repeatable
// on one database: it makes one visit and one consultation for the patient.

const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)
const DOCTOR_LOGIN = process.env.E2E_DOCTOR ?? 'e2e9.doctor'
const RECEPTION_LOGIN = process.env.E2E_RECEPTION ?? 'e2e9.reception'
const PATIENT = 'Invented Kiran Consult'

test.skip(!PASSWORD, 'Set E2E_PASSWORD (and the seeded users) for the consultations test')

async function shot(page: Page, name: string, project: string) {
  if (!SHOTS) return
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: `${SHOTS}/${project}-consultations-${name}.png`, fullPage: true })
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

test.setTimeout(150_000)

test('consultations: reception arrives a patient, the doctor consults under two journeys, submits, prints, reopens and submits version 2', async ({ browser }, info) => {
  const project = info.project.name

  // Reception opens today's visit for the invented patient, with the doctor the queue belongs to.
  const reception = await signedIn(browser, RECEPTION_LOGIN)
  await test.step('reception opens a visit for Dr Invented Asha', async () => {
    await reception.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Register / search' }).click()
    await reception.getByRole('searchbox', { name: /Name, mobile or patient ID/ }).fill(PATIENT)
    await reception.getByRole('button', { name: `Details of ${PATIENT}` }).click()
    await reception.getByRole('button', { name: 'New visit', exact: true }).click()
    const dialog = reception.getByRole('dialog', { name: `New visit · ${PATIENT}` })
    await dialog.getByLabel(/^Doctor/).selectOption({ label: 'Dr Invented Asha' })
    await dialog.getByRole('button', { name: 'Open visit' }).click()
    await reception.getByRole('dialog', { name: 'OP slip' }).getByRole('button', { name: 'Done' }).click()
  })

  const doctor = await signedIn(browser, DOCTOR_LOGIN)
  await test.step('the doctor sees the queue in sections and starts the consultation (REQ-CON-001)', async () => {
    await doctor.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'My patients' }).click()
    await expect(doctor.getByRole('heading', { name: 'My patients' })).toBeVisible()
    const waiting = doctor.getByRole('region', { name: 'Waiting' })
    await expect(waiting).toContainText(PATIENT)
    await expect(waiting).toContainText('Invented Mira Waiting')
    await expect(doctor.getByRole('region', { name: 'In consultation' })).toContainText('Invented Noor Draft')
    await expect(doctor.getByRole('region', { name: 'Seen today' })).toContainText('Invented Omar Done')
    await shot(doctor, '1-my-patients', project)
    await waiting.getByRole('row', { name: new RegExp(PATIENT) }).getByRole('button', { name: 'Start consultation' }).click()
    await expect(doctor.getByRole('heading', { name: `Consultation · ${PATIENT}` })).toBeVisible()
    await expect(doctor.getByRole('region', { name: 'Journeys' })).toContainText('No treatment journey is linked yet')
    await shot(doctor, '2-consultation-new', project)
  })

  await test.step('the doctor starts a journey from the consultation and links the other doctor’s Active journey (decision 6)', async () => {
    const journeys = doctor.getByRole('region', { name: 'Journeys' })
    await journeys.getByRole('button', { name: 'Start journey' }).click()
    const dialog = doctor.getByRole('dialog', { name: 'Start journey' })
    await dialog.getByLabel(/^Category/).selectOption({ label: 'Invented Facials' })
    await dialog.getByLabel(/^Treatment/).selectOption({ label: 'Invented Glow Facial' })
    await dialog.getByRole('button', { name: 'Start journey' }).click()
    await expect(journeys.getByRole('list', { name: 'Linked journeys' })).toContainText('Invented Glow Facial')
    await journeys.getByLabel('Add an Active journey').selectOption({ label: 'Invented Hair Therapy · Dr Invented Bimal' })
    await journeys.getByRole('button', { name: 'Add journey' }).click()
    await expect(journeys.getByRole('list', { name: 'Linked journeys' })).toContainText('Invented Hair Therapy')
  })

  await test.step('typed notes with versions: a draft is saved only by Save note (AC-VOI-01)', async () => {
    const complaints = doctor.getByRole('group', { name: 'Complaints note' })
    await complaints.getByRole('textbox', { name: 'Complaints' }).fill('Invented complaint: spots on the cheeks and thinning hair')
    await expect(complaints).toContainText('Unsaved change')
    await complaints.getByRole('button', { name: 'Save note' }).click()
    await expect(complaints).toContainText('Version 1')
    await complaints.getByRole('button', { name: 'Mark reviewed' }).click()
    await expect(complaints).toContainText('Version 1 · Reviewed')
    await doctor.getByRole('group', { name: 'Clinical observations note' }).getByRole('textbox', { name: 'Clinical observations' }).fill('Invented observation: mild comedones')
    await doctor.getByRole('group', { name: 'Clinical observations note' }).getByRole('button', { name: 'Save note' }).click()
    await expect(doctor.getByRole('group', { name: 'Clinical observations note' })).toContainText('Version 1')
  })

  await test.step('the doctor records items under each journey, and adds a keyword inline (AC-CON-03, AC-CON-04)', async () => {
    await doctor.getByLabel('Invented Weight (kg)').fill('62.5')
    await doctor.getByLabel('Invented BP (mmHg)').fill('118/76')
    // A diagnosis from the list under the facial, and a keyword typed here under the hair therapy.
    await doctor.getByRole('group', { name: 'Diagnosis' }).getByRole('button', { name: 'Invented Acne Spots' }).click()
    await doctor.getByLabel('New diagnosis keyword').fill('Invented Telogen Effluvium')
    await doctor.getByRole('button', { name: 'Add keyword' }).click()
    await expect(doctor.getByRole('group', { name: 'Diagnosis' }).getByRole('button', { name: 'Invented Telogen Effluvium' })).toHaveAttribute('aria-pressed', 'true')
    await doctor.getByLabel('Journey for Invented Acne Spots').selectOption({ label: 'Invented Glow Facial' })
    await doctor.getByLabel('Journey for Invented Telogen Effluvium').selectOption({ label: 'Invented Hair Therapy' })
    // A procedure under the facial.
    await doctor.getByLabel('Procedure', { exact: true }).selectOption({ label: 'Invented Glow Facial' })
    await doctor.getByRole('button', { name: 'Add procedure' }).click()
    await doctor.getByLabel('Instructions for Invented Glow Facial').fill('Invented: patch test first')
    await doctor.getByLabel('Journey for Invented Glow Facial').selectOption({ label: 'Invented Glow Facial' })
    // A medicine under the hair therapy.
    await doctor.getByLabel('Search medicine').fill('Invented')
    await doctor.getByRole('button', { name: 'Search', exact: true }).click()
    await doctor.getByRole('button', { name: 'Add Invented Paracetamol' }).click()
    await doctor.getByLabel('Remarks for Invented Paracetamol').fill('Invented: after food')
    await doctor.getByLabel('Journey for Invented Paracetamol').selectOption({ label: 'Invented Hair Therapy' })
    // An investigation and the follow-up.
    await doctor.getByRole('group', { name: 'Investigations' }).getByRole('button', { name: 'Invented Skin Swab' }).click()
    await doctor.getByLabel('Journey for Invented Skin Swab').selectOption({ label: 'Invented Glow Facial' })
    await doctor.getByLabel('Follow-up', { exact: true }).selectOption({ label: 'After an interval' })
    await doctor.getByLabel('Interval', { exact: true }).fill('2')
    await doctor.getByLabel('Interval unit').selectOption({ label: 'Weeks' })
    await doctor.getByLabel('Journey for follow-up').selectOption({ label: 'Invented Glow Facial' })
    await doctor.getByLabel('Note for the desk (billing)').fill('Invented: first session to be billed')
    await doctor.getByRole('group', { name: 'Treatment advised note' }).getByRole('textbox', { name: 'Treatment advised' }).fill('Invented advice: a course of facials and a hair therapy')
    await doctor.getByRole('group', { name: 'Treatment advised note' }).getByRole('button', { name: 'Save note' }).click()
    await expect(doctor.getByRole('group', { name: 'Treatment advised note' })).toContainText('Version 1')
    await doctor.getByRole('button', { name: 'Save draft' }).click()
    await expect(doctor.getByText('Draft saved.')).toBeVisible()
    await shot(doctor, '3-consultation-filled', project)
  })

  await test.step('Submit locks the consultation: read-only, Print case sheet and Reopen', async () => {
    await doctor.getByRole('button', { name: 'Submit consultation' }).click()
    await expect(doctor.getByText('Submitted · version 1')).toBeVisible()
    const content = doctor.getByRole('region', { name: 'Consultation', exact: true })
    await expect(content).toContainText('Invented Acne Spots')
    await expect(content).toContainText('Invented Telogen Effluvium')
    await expect(content).toContainText('Invented Paracetamol')
    await expect(doctor.getByRole('button', { name: 'Reopen' })).toBeVisible()
    await expect(doctor.getByRole('button', { name: 'Save draft' })).toHaveCount(0)
    await shot(doctor, '4-consultation-submitted', project)
  })

  await test.step('the case sheet shows the blocks of §10.1.6', async () => {
    await doctor.getByRole('button', { name: 'Print case sheet' }).click()
    const sheet = doctor.getByRole('article', { name: 'Case sheet' })
    await expect(sheet).toContainText(PATIENT)
    await expect(sheet.getByRole('region', { name: 'Clinical' })).toContainText('Invented observation: mild comedones')
    await expect(sheet.getByRole('table', { name: 'Medicines' })).toContainText('Invented Paracetamol')
    await expect(sheet).toContainText('Invented Glow Facial, Invented Hair Therapy')
    await expect(sheet).toContainText('Consultant signature')
    await shot(doctor, '5-case-sheet', project)
    await doctor.goBack()
  })

  await test.step('Reopen with a reason, change, submit version 2: both versions are kept with who, when and why', async () => {
    await doctor.getByRole('button', { name: 'Reopen' }).click()
    const dialog = doctor.getByRole('dialog', { name: 'Reopen consultation' })
    await dialog.getByRole('button', { name: 'Reopen consultation' }).click()
    await expect(dialog.getByText('Enter the reason for reopening.')).toBeVisible()
    await dialog.getByLabel(/^Reason/).fill('Invented reason: the billing note was incomplete')
    await shot(doctor, '6-reopen-dialog', project)
    await dialog.getByRole('button', { name: 'Reopen consultation' }).click()
    await expect(doctor.getByRole('button', { name: 'Submit consultation' })).toBeVisible()
    await doctor.getByLabel('Note for the desk (billing)').fill('Invented: first session to be billed, second at a discount')
    await doctor.getByRole('button', { name: 'Submit consultation' }).click()
    await expect(doctor.getByText('Submitted · version 2')).toBeVisible()
    const versions = doctor.getByRole('list', { name: 'Versions' })
    await expect(versions.getByRole('button')).toHaveCount(2)
    await expect(versions.getByRole('button').first()).toContainText('Version 2')
    await expect(versions.getByRole('button').first()).toContainText('Invented reason: the billing note was incomplete')
    await expect(versions.getByRole('button').nth(1)).toContainText('Version 1')
    await shot(doctor, '7-version-history', project)
    await versions.getByRole('button').nth(1).click()
    await expect(doctor.getByRole('region', { name: 'Consultation', exact: true })).toContainText('Invented: first session to be billed')
    await expect(doctor.getByRole('region', { name: 'Consultation', exact: true })).not.toContainText('second at a discount')
  })

  await test.step('the journey view lists the consultation with only its own items (AC-CON-03)', async () => {
    await doctor.getByRole('region', { name: 'Treatments' }).getByRole('button', { name: 'Open Invented Glow Facial' }).click()
    await expect(doctor.getByRole('heading', { name: 'Invented Glow Facial' })).toBeVisible()
    const section = doctor.getByRole('region', { name: 'Consultations' })
    await expect(section).toContainText('Invented Acne Spots')
    await expect(section).toContainText('Invented Glow Facial')
    await expect(section).not.toContainText('Invented Paracetamol')
    await shot(doctor, '8-journey-consultations', project)
  })
})
