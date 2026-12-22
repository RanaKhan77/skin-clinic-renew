import { expect, test, type Browser, type Page } from '@playwright/test'

// F-11-T7 (Master PRD F-11-T07; PRD #95 req. 2, 3, 10, 12 to 18, 22): Reception > Billing, New procedure bill, Bill, Payments,
// Patient bills and Day close at desktop width, with screenshots for the sign-off beside the prototype's billing and day
// close screens and the bill print. Tablet runs in the later pass and mobile web is paused (decision 7744215012 on #11).
//
// Needs the lane's invented data (seed: an administrator, a reception user and a manager with one invented password in
// E2E_PASSWORD; invented masters; the doctor "Dr Invented Demo" with fees; the procedure "Invented Acne Peel" with a rate, a
// tax rate and an HSN/SAC; a card mode that needs a reference; the invented patient "Invented Bina Billing" with an open visit
// today and an Active acne journey; yesterday closed). The test is not repeatable on one database: it bills the visit, takes
// payments, refunds and closes today.

const PASSWORD = process.env.E2E_PASSWORD
const SHOTS = process.env.E2E_SCREENSHOTS // folder for sign-off screenshots (optional)
const RECEPTION = process.env.E2E_RECEPTION ?? 'e2e11.reception'
const MANAGER = process.env.E2E_MANAGER ?? 'e2e11.manager'
const ADMIN = process.env.E2E_ADMIN ?? 'e2e11.admin'
const PATIENT = 'Invented Bina Billing'

test.skip(!PASSWORD, 'Set E2E_PASSWORD (and the seeded users) for the billing test')
test.setTimeout(240_000)

async function shot(page: Page, name: string, project: string) {
  if (!SHOTS) return
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: `${SHOTS}/${project}-billing-${name}.png`, fullPage: true })
}

async function signedIn(browser: Browser, login: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage()
  // The print dialog is the browser's own: the page asks for it, the test only checks that it was asked for.
  await page.addInitScript(() => {
    ;(window as unknown as { printed: number }).printed = 0
    window.print = () => {
      ;(window as unknown as { printed: number }).printed += 1
    }
  })
  await page.goto('/sign-in')
  await page.getByLabel(/Username or mobile/).fill(login)
  await page.getByLabel(/Password/).fill(PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: /Welcome/ })).toBeVisible({ timeout: 15_000 })
  return page
}

/** Every column of the sheet's tables is on the paper: nothing sits behind a sideways scroll at the printable width of A4 and
 *  A5 (12 mm margins). A cut column would be missing from the printed bill (AC-BIL-04). */
async function fitsThePaper(page: Page) {
  const size = page.viewportSize()!
  await page.emulateMedia({ media: 'print' })
  for (const [paper, width] of [['A4', 703], ['A5', 469]] as const) {
    await page.setViewportSize({ width, height: 1000 })
    const over = await page.evaluate((name) => {
      const sheet = document.querySelector('[data-print-sheet]')!
      const was = sheet.getAttribute('data-paper')!
      sheet.setAttribute('data-paper', name)
      const cut = [...sheet.querySelectorAll('.overflow-x-auto')].map((e) => e.scrollWidth - e.clientWidth)
      sheet.setAttribute('data-paper', was)
      return Math.max(0, ...cut)
    }, paper)
    expect(over, `px cut off on ${paper}`).toBe(0)
  }
  await page.setViewportSize(size)
  await page.emulateMedia({ media: 'screen' })
}

/** The amount text of a ₹ cell as the server's decimal string: "₹ 12,345.60" gives "12345.60". */
const amountOf = (text: string) => text.replace(/[^\d.]/g, '')

test('billing: reception bills the consultation and an acne procedure under a journey, takes payments, prints, a manager refunds, the day closes', async ({ browser }, info) => {
  const project = info.project.name
  const page = await signedIn(browser, RECEPTION)
  const menu = page.getByRole('navigation', { name: 'Main menu' })
  let billUrl = ''

  await test.step('the Money menu opens Billing on the visits to bill', async () => {
    await expect(menu.getByRole('link', { name: 'Billing' })).toBeVisible()
    await expect(menu.getByRole('link', { name: 'Payments' })).toBeVisible()
    await expect(menu.getByRole('link', { name: 'Day close' })).toBeVisible()
    await menu.getByRole('link', { name: 'Billing' }).click()
    await expect(page.getByRole('heading', { name: 'Billing', exact: true })).toBeVisible()
    const row = page.getByRole('row', { name: new RegExp(PATIENT) })
    await expect(row).toContainText('200.00')
    await expect(row).toContainText('500.00')
    await expect(page.getByRole('region', { name: 'Today by payment mode' })).toBeVisible()
    // No action button is hidden behind the table's sideways scroll.
    expect(await page.evaluate(() => Math.max(0, ...[...document.querySelectorAll('main .overflow-x-auto')].map((e) => e.scrollWidth - e.clientWidth)))).toBe(0)
    await shot(page, '1-billing-to-bill', project)
  })

  await test.step('one action creates the consultation bill', async () => {
    await page.getByRole('row', { name: new RegExp(PATIENT) }).getByRole('button', { name: /Create consultation bill/ }).click()
    await expect(page.getByRole('heading', { name: /^Bill .*\/consultation\// })).toBeVisible()
    await expect(page.getByRole('row', { name: /Registration fee/ })).toBeVisible()
    await expect(page.getByRole('row', { name: /Consultation charge/ })).toBeVisible()
    await expect(page.getByRole('group', { name: 'Bill totals' })).toContainText('Total')
    await shot(page, '2-consultation-bill', project)
  })

  await test.step('a procedure bill under the patient’s Active journey, totals from the server', async () => {
    await menu.getByRole('link', { name: 'Billing' }).click()
    await page.getByRole('row', { name: new RegExp(PATIENT) }).getByRole('button', { name: /New procedure bill/ }).click()
    await expect(page.getByRole('heading', { name: 'New procedure bill' })).toBeVisible()
    const line = page.getByRole('group', { name: 'Line 1' })
    await line.getByLabel('Procedure').selectOption({ label: 'Invented Acne Peel' })
    await line.getByLabel('Journey').selectOption({ index: 1 })
    const totals = page.getByRole('group', { name: 'Bill totals' })
    await expect(totals).toContainText('Total to pay')
    await expect(totals).toContainText('Rupees')
    await shot(page, '3-new-procedure-bill', project)
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(page.getByRole('heading', { name: /^Bill .*\/procedure\// })).toBeVisible()
    billUrl = page.url()
    await expect(page.getByRole('row', { name: /Invented Acne Peel/ })).toContainText('999311')
    await shot(page, '4-procedure-bill', project)
  })

  await test.step('a manager edits the unpaid procedure bill; the preview comes from the bill itself (Verify R3)', async () => {
    const manager = await signedIn(browser, MANAGER)
    await manager.goto(new URL(billUrl).pathname)
    const previewed = manager.waitForResponse((r) => /\/billing\/bills\/\d+\/preview$/.test(r.url()) && r.status() === 200)
    await manager.getByRole('button', { name: 'Edit' }).click()
    await expect(manager.getByRole('heading', { name: 'Edit procedure bill' })).toBeVisible()
    await previewed
    const line = manager.getByRole('group', { name: 'Line 1' })
    await line.getByLabel('Quantity').fill('2')
    const totals = manager.getByRole('group', { name: 'Bill totals' })
    // 2 x 2,000.00 and 12% GST: the server's preview, not the total of the line before the change.
    await expect(totals.getByText('₹ 4,480.00')).toBeVisible()
    await expect(manager.getByText('Working out the new totals…')).toBeHidden()
    await manager.getByLabel(/Reason for the edit/).fill('Invented: two areas treated')
    await shot(manager, '19-edit-procedure-bill', project)
    await manager.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(manager.getByRole('heading', { name: /^Bill .*\/procedure\// })).toBeVisible()
    // What the manager saw in the preview is what was saved, read again from the server.
    await manager.reload()
    await expect(manager.getByRole('group', { name: 'Bill totals' }).getByText('₹ 4,480.00').first()).toBeVisible()
    await manager.context().close()
  })

  await test.step('a user who may start journeys starts one from the bill form and it lands on the line (PRD #95 req. 3)', async () => {
    const admin = await signedIn(browser, ADMIN)
    await admin.goto('/reception/billing')
    await admin.getByRole('row', { name: new RegExp(PATIENT) }).getByRole('button', { name: /New procedure bill/ }).click()
    const line = admin.getByRole('group', { name: 'Line 1' })
    await line.getByLabel('Procedure').selectOption({ label: 'Invented Acne Peel' })
    await line.getByLabel('Comment').fill('Invented comment')
    await admin.getByRole('button', { name: 'Start a journey' }).click()
    const dialog = admin.getByRole('dialog', { name: 'Start journey' })
    await dialog.getByLabel(/Category/).selectOption({ index: 2 })
    await dialog.getByLabel('Treatment').selectOption({ index: 1 })
    await dialog.getByRole('button', { name: 'Start journey' }).click()
    await expect(dialog).toBeHidden()
    await expect(line.getByLabel('Journey')).not.toHaveValue('')
    await expect(line.getByLabel('Comment')).toHaveValue('Invented comment')
    await shot(admin, '20-start-a-journey', project)
    await admin.context().close()
  })

  await test.step('the bill and the consolidated bill open as print pages and ask the browser to print', async () => {
    await page.getByRole('group', { name: 'Print the bill' }).getByRole('button', { name: 'Print' }).click()
    await expect(page.getByRole('heading', { name: 'Procedure bill', exact: true })).toBeVisible()
    await expect(page.getByRole('article')).toBeVisible()
    await expect.poll(() => page.evaluate(() => (window as unknown as { printed: number }).printed)).toBeGreaterThan(0)
    await shot(page, '5-procedure-bill-print', project)
    await fitsThePaper(page)
    await page.getByRole('button', { name: 'Back' }).click()
    await page.getByRole('group', { name: 'Print the consolidated bill of the visit' }).getByRole('button', { name: 'Print' }).click()
    await expect(page.getByRole('heading', { name: 'Consolidated bill', exact: true })).toBeVisible()
    await expect(page.getByRole('article')).toContainText('Invented Acne Peel')
    await shot(page, '6-consolidated-bill-print', project)
    await fitsThePaper(page)
    await page.getByRole('button', { name: 'Back' }).click()
  })

  await test.step('a part payment in two modes, allocated oldest first; the receipt prints', async () => {
    await page.getByRole('link', { name: 'Take payment' }).click()
    await expect(page.getByRole('heading', { name: 'Payments', exact: true })).toBeVisible()
    const bills = page.getByRole('table', { name: 'Bills to settle' })
    await expect(bills).toBeVisible()
    await page.getByRole('group', { name: 'Payment mode 1' }).getByLabel('Amount').fill('1000')
    await page.getByRole('button', { name: 'Add mode' }).click()
    const second = page.getByRole('group', { name: 'Payment mode 2' })
    await second.getByLabel('Mode', { exact: true }).selectOption({ label: 'Invented Card' })
    await second.getByLabel(/^Reference/).fill('4321')
    await second.getByLabel('Amount').fill('500')
    await shot(page, '7-payment-form', project)
    await page.getByRole('button', { name: 'Save payment' }).click()
    const receipt = page.getByRole('region', { name: 'Receipt' })
    await expect(receipt).toContainText('Payment saved')
    await expect(receipt).toContainText('1,500.00')
    await shot(page, '8-receipt', project)
    await receipt.getByRole('button', { name: 'Print' }).click()
    await expect(page.getByRole('heading', { name: 'Payment receipt', exact: true })).toBeVisible()
    await shot(page, '9-receipt-print', project)
    await fitsThePaper(page)
    await page.getByRole('button', { name: 'Back' }).click()
  })

  await test.step('the balance is outstanding and is settled on a second payment (AC-BIL-02)', async () => {
    const bills = page.getByRole('table', { name: 'Bills to settle' })
    await expect(bills.getByRole('row').nth(1)).toBeVisible()
    const cells = await bills.locator('tbody tr td:nth-child(3)').allTextContents()
    let paise = 0
    for (const cell of cells) paise += Math.round(Number(amountOf(cell)) * 100)
    expect(paise).toBeGreaterThan(0)
    const owed = `${Math.floor(paise / 100)}.${String(paise % 100).padStart(2, '0')}`
    await page.getByRole('group', { name: 'Payment mode 1' }).getByLabel('Amount').fill(owed)
    await page.getByRole('button', { name: 'Save payment' }).click()
    const settled = page.getByRole('region', { name: 'Receipt' })
    await expect(settled).toContainText('Payment saved')
    // The second payment settles everything that was owed: what it applied to bills is the balance it started from.
    const applied = await settled.locator('dt', { hasText: 'Applied to bills' }).locator('+ dd').innerText()
    expect(amountOf(applied)).toBe(owed)
    // And nothing is left to settle for the patient.
    await page.goto(page.url())
    await expect(page.getByText('Nothing is outstanding for this patient')).toBeVisible()
  })

  await test.step('the patient’s bills page lists bills, payments and refunds', async () => {
    await menu.getByRole('link', { name: 'Patients' }).click()
    await page.getByRole('searchbox', { name: /Search name, mobile or patient ID/ }).fill(PATIENT)
    await page.getByRole('button', { name: `Details of ${PATIENT}` }).click()
    await page.getByRole('link', { name: 'Bills and payments' }).click()
    await expect(page.getByRole('heading', { name: `Bills · ${PATIENT}` })).toBeVisible()
    await expect(page.getByRole('table', { name: 'Bills' })).toContainText('Paid')
    await shot(page, '10-patient-bills', project)
  })

  await test.step('a manager refunds part of the procedure bill with a reason (decision 5)', async () => {
    const manager = await signedIn(browser, MANAGER)
    await manager.goto(new URL(billUrl).pathname)
    await expect(manager.getByRole('heading', { name: /^Bill .*\/procedure\// })).toBeVisible()
    await manager.getByRole('button', { name: 'Refund' }).click()
    const dialog = manager.getByRole('dialog', { name: 'Refund' })
    await dialog.getByLabel('Amount').fill('100')
    await dialog.getByLabel(/Reason/).fill('Invented: one area not treated')
    await shot(manager, '11-refund-dialog', project)
    await dialog.getByRole('button', { name: 'Record refund' }).click()
    await expect(manager.getByText('The refund is recorded.')).toBeVisible()
    await expect(manager.getByRole('region', { name: 'Refunds' })).toContainText('Invented: one area not treated')
    await shot(manager, '12-bill-after-refund', project)
    await manager.context().close()
  })

  await test.step('a patient registered at the desk is billed from the OP slip', async () => {
    await menu.getByRole('link', { name: 'Register / search' }).click()
    const form = page.getByRole('form', { name: 'New patient' })
    const stamp = String(Date.now()).slice(-8)
    await form.getByLabel(/^Full name/).fill(`Invented Chitra Slip ${stamp.slice(-3)}`)
    await form.getByLabel(/^Mobile/).fill(`9${stamp.padStart(9, '1')}`)
    await form.getByLabel(/Age \(years\)/).fill('29')
    await form.getByLabel(/^Gender/).selectOption({ index: 1 })
    await form.getByLabel(/^Doctor/).selectOption({ index: 1 })
    await form.getByRole('button', { name: 'Save and open visit' }).click()
    const slip = page.getByRole('dialog', { name: 'OP slip' })
    await expect(slip.getByRole('button', { name: 'Create consultation bill' })).toBeVisible()
    await shot(page, '13-op-slip-with-bill-action', project)
    await slip.getByRole('button', { name: 'Create consultation bill' }).click()
    await expect(page.getByRole('heading', { name: /^Bill .*\/consultation\// })).toBeVisible()
  })

  await test.step('Outstanding and All list the bills with their status', async () => {
    await menu.getByRole('link', { name: 'Billing' }).click()
    await page.getByRole('link', { name: 'Outstanding' }).click()
    await expect(page.getByRole('heading', { name: 'Billing', exact: true })).toBeVisible()
    await expect(page.getByRole('table', { name: 'Outstanding bills' })).toBeVisible()
    await shot(page, '14-outstanding', project)
    await page.getByRole('link', { name: 'All', exact: true }).click()
    await expect(page.getByRole('table', { name: 'Bills' })).toBeVisible()
    await shot(page, '15-all-bills', project)
  })

  await test.step('the day closes with the counted cash; the closed day is locked and prints', async () => {
    await menu.getByRole('link', { name: 'Day close' }).click()
    await expect(page.getByRole('heading', { name: 'Day close', exact: true })).toBeVisible()
    await page.getByLabel('Head').selectOption({ index: 0 })
    await page.getByLabel('Expense amount').fill('75.50')
    await page.getByLabel('Note').fill('Invented: parcel to the lab')
    await page.getByRole('button', { name: 'Add expense' }).click()
    await expect(page.getByRole('table', { name: 'Petty expenses' })).toContainText('75.50')
    // Where the opening cash is entered, the expected cash is worked out from it at the close.
    const opening = page.getByLabel('Opening cash')
    let counted = '1000'
    if (await opening.count()) await opening.fill('1000')
    else counted = amountOf(await page.locator('dt', { hasText: 'Expected cash' }).locator('+ dd').innerText())
    await page.getByLabel('Cash counted').fill(counted)
    await page.getByLabel('Reason for a difference').fill('Invented: the count is the expected cash')
    await shot(page, '16-day-close-open', project)
    await page.getByRole('button', { name: 'Close the day' }).click()
    await expect(page.getByText(/^Closed by/)).toBeVisible()
    await expect(page.getByRole('button', { name: 'Close the day' })).toBeHidden()
    await expect(page.getByRole('button', { name: 'Add expense' })).toBeHidden()
    await shot(page, '17-day-close-closed', project)
    await page.getByRole('group', { name: 'Print the day close' }).getByRole('button', { name: 'Print' }).click()
    await expect(page.getByRole('heading', { name: 'Day close', exact: true })).toBeVisible()
    await shot(page, '18-day-close-print', project)
    await fitsThePaper(page)
  })
})
