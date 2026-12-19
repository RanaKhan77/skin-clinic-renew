import { expect, test, type Browser, type Page } from '@playwright/test'

// F-07-T5 (Master PRD F-07-T04; PRD #70 req. 5 to 9, 14; AC-ASM-01 to AC-ASM-03): the initial assessment at desktop
// width, with screenshots for the sign-off beside the prototype's "Initial assessment" page and masters list. Tablet
// runs in the later pass and mobile web is paused (Product Owner decision 7744215012 on #11).
//
// Needs the lane's invented data (seed: an administrator, a doctor and a receptionist with one invented password in
// E2E_PASSWORD; a reception-intake checklist already used by one assessment; the invented patients "Invented Maya
// Fillin" (no assessment), "Invented Nina Returning" (an earlier assessment) and "Invented Omar Notdone"; invented
// concerns and areas). The test is not repeatable on one database: it fills each patient's assessment once.

const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)
const ADMIN_LOGIN = process.env.E2E_ADMIN ?? 'e2ea.admin'
const DOCTOR_LOGIN = process.env.E2E_DOCTOR ?? 'e2ea.doctor'
const RECEPTION_LOGIN = process.env.E2E_RECEPTION ?? 'e2ea.reception'
const FILL = 'Invented Maya Fillin'
const RETURNING = 'Invented Nina Returning'
const NOT_DONE = 'Invented Omar Notdone'

test.skip(!PASSWORD, 'Set E2E_PASSWORD (and the seeded users) for the assessments test')

async function shot(page: Page, name: string, project: string) {
  if (!SHOTS) return
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: `${SHOTS}/${project}-assessments-${name}.png`, fullPage: true })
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

/** Searches the patient on Reception › Register / search and opens the details panel's Assessment section. */
async function openPanel(page: Page, name: string) {
  await page.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Register / search' }).click()
  await page.getByRole('searchbox', { name: /Name, mobile or patient ID/ }).fill(name)
  await page.getByRole('button', { name: `Details of ${name}` }).click()
  const section = page.getByRole('region', { name: 'Assessment' })
  await expect(section).toBeVisible()
  return section
}

/** Opens today's visit for the patient from the details panel, as reception does at arrival. */
async function openVisit(page: Page, name: string) {
  await page.getByRole('button', { name: 'New visit', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: `New visit · ${name}` })
  await dialog.getByLabel(/^Doctor/).selectOption({ index: 1 })
  await dialog.getByRole('button', { name: 'Open visit' }).click()
  await page.getByRole('dialog', { name: 'OP slip' }).getByRole('button', { name: 'Done' }).click()
}

test.setTimeout(90_000)

test('assessments: the administrator adds an option, reception fills and carries forward, the doctor updates and sees both versions', async ({ browser }, info) => {
  const project = info.project.name

  // The administrator adds an option in Settings › Checklists; the version was used, so the save makes version 2.
  const admin = await signedIn(browser, ADMIN_LOGIN)
  await test.step('the administrator adds an option to the skin-type question: a used version makes version 2', async () => {
    await admin.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Checklists' }).click()
    await expect(admin.getByRole('heading', { name: 'Checklists' })).toBeVisible()
    await expect(admin.getByRole('table', { name: 'Checklists' })).toContainText('Version 1')
    await shot(admin, '1-checklists-list', project)
    await admin.getByRole('link', { name: 'Invented Reception Intake' }).click()
    await expect(admin.getByRole('heading', { name: 'Invented Reception Intake' })).toBeVisible()
    await expect(admin.getByText(/This version is in use: saving creates version 2\./)).toBeVisible()
    const question = admin.getByRole('group', { name: 'Question 1' })
    await question.getByRole('button', { name: 'Add option' }).click()
    await question.getByRole('group', { name: 'Option 4' }).getByRole('textbox', { name: 'Option label' }).fill('Invented Combination')
    await shot(admin, '2-checklist-builder', project)
    await admin.getByRole('button', { name: 'Preview' }).click()
    await expect(admin.getByRole('region', { name: 'Preview' }).getByRole('radio', { name: 'Invented Combination' })).toBeDisabled()
    await shot(admin, '3-checklist-preview', project)
    await admin.getByRole('button', { name: 'Back to editing' }).click()
    await admin.getByRole('button', { name: 'Save checklist' }).click()
    await expect(admin.getByText('Saved as version 2. The earlier version and its answers are unchanged.')).toBeVisible()
    const versions = admin.getByRole('list', { name: 'Versions' })
    await expect(versions.getByRole('button').first()).toContainText('Version 2')
    await expect(versions.getByRole('button').first()).toContainText('Current')
    await shot(admin, '4-checklist-versions', project)
    await admin.getByRole('navigation', { name: 'Main menu' }).getByRole('link', { name: 'Masters & pricing' }).click()
    await admin.getByRole('navigation', { name: 'Masters' }).getByRole('link', { name: /^Concerns/ }).click()
    await expect(admin.getByRole('heading', { name: 'Concerns' }).first()).toBeVisible()
    await shot(admin, '5-masters-concerns', project)
  })

  // Reception opens today's visit for an invented patient and fills the assessment on the new version.
  const reception = await signedIn(browser, RECEPTION_LOGIN)
  await test.step('reception opens a visit and fills the assessment (AC-ASM-02: not done, nothing blocked)', async () => {
    const section = await openPanel(reception, FILL)
    await expect(section.getByText('No assessment yet')).toBeVisible()
    await openVisit(reception, FILL)
    await expect(section.getByText('Assessment not done')).toBeVisible()
    await expect(reception.getByRole('region', { name: 'Documents' })).toBeVisible()
    await shot(reception, '6-panel-not-done', project)
    await section.getByRole('button', { name: 'Fill assessment' }).click()
    await expect(reception.getByRole('heading', { name: `Initial assessment · ${FILL}` })).toBeVisible()
    await reception.getByLabel(/Main reason for the visit/).selectOption({ label: 'Invented Breakouts' })
    await reception.getByRole('group', { name: 'Other concerns' }).getByRole('checkbox', { name: 'Invented Dull Skin' }).check()
    await reception.getByRole('group', { name: 'Areas of concern' }).getByRole('checkbox', { name: 'Invented Face' }).check()
    await reception.getByRole('radiogroup', { name: /skin type/ }).getByRole('radio', { name: 'Invented Combination' }).check()
    await reception.getByRole('radiogroup', { name: /taking any medicines/ }).getByRole('radio', { name: 'No' }).check()
    await reception.getByRole('textbox', { name: /known allergies/ }).fill('Invented: none known')
    await reception.getByRole('textbox', { name: 'Reception observations' }).fill('Invented observation: first visit')
    await shot(reception, '7-assessment-form', project)
    await reception.getByRole('button', { name: 'Save assessment' }).click()
    await expect(reception.getByRole('heading', { name: `Assessment · ${FILL}` })).toBeVisible()
    const answers = reception.getByRole('region', { name: 'Answers' })
    await expect(answers).toContainText('Invented Combination')
    await expect(answers).toContainText('Checklist version 2')
    await shot(reception, '8-assessment-view', project)
  })

  await test.step('on a second invented visit reception chooses No change (AC-ASM-01); a visit with none stays not done', async () => {
    const section = await openPanel(reception, RETURNING)
    await openVisit(reception, RETURNING)
    await expect(section.getByRole('group', { name: 'Last assessment' })).toContainText('Invented Breakouts')
    await expect(section.getByRole('button', { name: 'Update' })).toBeVisible()
    await shot(reception, '9-panel-returning', project)
    await section.getByRole('button', { name: 'No change' }).click()
    await expect(section.getByText('Assessment done')).toBeVisible()
    await shot(reception, '10-panel-carried-forward', project)
    const other = await openPanel(reception, NOT_DONE)
    await openVisit(reception, NOT_DONE)
    await expect(other.getByText('Assessment not done')).toBeVisible()
  })

  // The doctor updates an answer and sees both versions.
  const doctor = await signedIn(browser, DOCTOR_LOGIN)
  await test.step('the doctor sees the missing assessment, then updates an answer: both versions with who and when (AC-ASM-03)', async () => {
    const none = await openPanel(doctor, NOT_DONE)
    await expect(none.getByText('Assessment not done')).toBeVisible()
    await expect(none.getByRole('button', { name: 'Fill assessment' })).toBeVisible()
    const section = await openPanel(doctor, RETURNING)
    await expect(section.getByText('Assessment done')).toBeVisible()
    await section.getByRole('button', { name: 'View' }).first().click()
    await expect(doctor.getByRole('heading', { name: `Assessment · ${RETURNING}` })).toBeVisible()
    await expect(doctor.getByRole('list', { name: 'Versions' }).getByRole('button')).toHaveCount(1)
    await doctor.getByRole('button', { name: 'Update' }).click()
    await expect(doctor.getByRole('heading', { name: `Initial assessment · ${RETURNING}` })).toBeVisible()
    await doctor.getByRole('radiogroup', { name: /skin type/ }).getByRole('radio', { name: 'Invented Oily' }).check()
    await shot(doctor, '11-doctor-update-form', project)
    await doctor.getByRole('button', { name: 'Save new version' }).click()
    await expect(doctor.getByRole('heading', { name: `Assessment · ${RETURNING}` })).toBeVisible()
    const versions = doctor.getByRole('list', { name: 'Versions' })
    await expect(versions.getByRole('button')).toHaveCount(2)
    await expect(versions.getByRole('button').first()).toContainText('Version 2')
    await expect(versions.getByRole('button').first()).toContainText('Updated')
    await expect(versions.getByRole('button').first()).toContainText('Changed:')
    await expect(versions.getByRole('button').nth(1)).toContainText('Version 1')
    await expect(versions.getByRole('button').nth(1)).toContainText('Carried forward')
    await shot(doctor, '12-assessment-versions', project)
    await versions.getByRole('button').nth(1).click()
    await expect(doctor.getByRole('region', { name: 'Answers' })).toContainText('Version 1')
    await shot(doctor, '13-assessment-earlier-version', project)
  })
})
