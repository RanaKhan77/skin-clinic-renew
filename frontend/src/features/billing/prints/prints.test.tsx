import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode } from 'react'
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fakeFetch, json, ME, on, token, type Route as FakeRoute } from '../../../test/fakeApi'
import { renderApp } from '../../../test/renderApp'
import { makeQueryClient } from '../../../lib/queryClient'
import { ConsolidatedBillPrint } from './ConsolidatedBillPrint'
import { ConsultationBillPrint } from './ConsultationBillPrint'
import { PrintDocumentActions } from './PrintDocumentActions'
import { PrintPage } from './PrintPage'
import { ProcedureBillPrint } from './ProcedureBillPrint'
import type { BillPrint, ConsolidatedPrint, PrintLine } from './printsApi'

// F-11-T3 (Master PRD F-11-T06 part; PRD #95 req. 4, 18; REQ-PRT-002 to REQ-PRT-008, AC-BIL-04): the consultation,
// procedure and consolidated bill pages show the blocks and fields of Master PRD §10.1.1, §10.1.2 and §10.1.4 in
// their order, A4 or A5, with the DUPLICATE and CANCELLED marks and the page counter, and add nothing up. Invented
// data only.

const base = {
  document_id: 7,
  copy_number: 1,
  duplicate: false,
  header: { name: 'Test Clinic Trivandrum', header_lines: ['Skin and hair care'], address: '1 Test Road', phone: '0000 000000', email: 'desk@test.invalid', gstin: '00TESTGSTIN00Z0', drug_licence_numbers: null, logo_url: null, logo_expires_in: null },
  clinic_type: 'Test Skin Clinic',
  paper_size: 'A4',
  patient: { id: 3, patient_number: 'TP-0003', title: 'Ms', full_name: 'Test Patient Three', age: 34, gender: 'Female', mobile: '+910000000003', address: '9 Test Lane' },
  total_in_words: 'Rupees Eight Hundred Twenty Six Only',
  marks: { duplicate: false, cancelled: null, edited_on: null },
  footer: {
    declaration: 'Test declaration text.',
    terms: 'Test terms text.',
    computer_generated: 'This is a computer-generated document.',
    prepared_by: { name: 'Test Desk', date: '2026-12-21', time: '10:00' },
    billed_by: { name: 'Test Desk', date: '2026-12-21', time: '10:05' },
    settled_by: { name: 'Test Manager', date: '2026-12-21', time: '10:30' },
  },
}

const line = (over: Partial<PrintLine>): PrintLine => ({
  no: 1, item_kind: 'procedure', name: 'Test Acne Peel', hsn_sac: '999722', clinical_type: 'cosmetic', comment: 'Test comment', journey: 'Test Acne',
  corporate_discount_name: 'Test Corporate Plan', entry_mode: 'exclusive', rate: '1000.00', quantity: '1', gross: '1000.00', discount: '100.00',
  after_discount: '900.00', taxable: '900.00', cgst_pct: '9.000', sgst_pct: '9.000', igst_pct: '0.000', cess_pct: '0.000', gst_pct: '18.000',
  cgst: '81.00', sgst: '81.00', igst: '0.00', cess: '0.00', gst_amount: '162.00', amount: '1062.00', ...over,
})

const totals = {
  total_rate: '1000.00', total_discount: '100.00', non_taxable: '0.00', taxable: '900.00', cgst: '81.00', sgst: '81.00', igst: '0.00', total_gst: '162.00',
  cess: null, net: '1062.00', round_off: null, total: '1062.00',
  tax_rows: [{ cgst_pct: '9.000', sgst_pct: '9.000', cess_pct: null, taxable: '900.00', cgst: '81.00', sgst: '81.00' }],
}

const payment = {
  status: 'part_paid', received: '300.00', balance_due: '762.00',
  payments: [{ allocation_id: 1, receipt_number: 'TB1/RC/2026-27/0001', date: '2026-12-21', applied: '300.00', whole: true, payment_amount: '300.00', modes: [{ mode: 'Cash', amount: '200.00' }, { mode: 'Test Card', amount: '100.00' }] }],
  refunds: [],
}

const consultation: BillPrint = {
  ...base, kind: 'consultation_bill', title: 'OP / CONSULTATION BILL',
  visit: { visit_number: 'OP-0042', date: '2026-12-21', time: '09:30', department: 'Dermatology', doctor: 'Dr Test Doctor', visit_type: 'Consultation' },
  bill: { bill_number: 'TB1/consultation/2026-27/0001', bill_date: '2026-12-21', origin: 'clinic' },
  lines: [line({ no: 1, item_kind: 'registration', name: 'Registration', hsn_sac: '999311', rate: '200.00', gross: '200.00', discount: '0.00', after_discount: '200.00', taxable: '200.00', cgst: '18.00', sgst: '18.00', gst_amount: '36.00', amount: '236.00' }),
    line({ no: 2, item_kind: 'consultation', name: 'Consultation', hsn_sac: '999312', rate: '500.00', gross: '500.00', discount: '0.00', after_discount: '500.00', taxable: '500.00', cgst: '45.00', sgst: '45.00', gst_amount: '90.00', amount: '590.00' })],
  totals: { ...totals, total: '826.00', taxable: '700.00', cgst: '63.00', sgst: '63.00', total_gst: '126.00', tax_rows: [{ cgst_pct: '9.000', sgst_pct: '9.000', cess_pct: null, taxable: '700.00', cgst: '63.00', sgst: '63.00' }] },
  payment, next_appointment: { date: '2027-01-05', time: '11:00', doctor: 'Dr Test Doctor' },
}

const procedure: BillPrint = {
  ...base, kind: 'procedure_bill', title: 'PROCEDURE BILL', total_in_words: 'Rupees One Thousand Sixty Two Only',
  visit: consultation.visit, bill: { bill_number: 'TB1/procedure/2026-27/0001', bill_date: '2026-12-21', origin: 'clinic' },
  lines: [line({}), line({ no: 2, name: 'Test Plain Service', journey: null, corporate_discount_name: null, comment: null, hsn_sac: '999800' })],
  totals: { ...totals, round_off: '0.40', cess: '12.00' }, payment,
}

const consolidated: ConsolidatedPrint = {
  ...base, kind: 'consolidated_bill', title: 'CONSOLIDATED BILL', date: '2026-12-21', visit: { visit_number: 'OP-0042' },
  consultation: { visit_type: 'Consultation', department: 'Dermatology', doctor: 'Dr Test Doctor', registration_charge: '200.00', consultation_charge: '500.00', cgst: '63.00', sgst: '63.00', lines: [] },
  procedures: { lines: [{ ...line({}), bill_number: 'TB1/procedure/2026-27/0001' }], total_discount: '100.00' },
  pharmacy: { lines: [] },
  bills: [{ bill_number: 'TB1/procedure/2026-27/0001', kind: 'procedure', total: '1062.00' }],
  total_to_pay: '1888.00', round_off: null, received: '0.00', balance_due: '1888.00', total_in_words: 'Rupees One Thousand Eight Hundred Eighty Eight Only',
}

/** The labels appear in the sheet's text in this order. */
function inOrder(sheet: HTMLElement, labels: string[]) {
  const text = sheet.textContent ?? ''
  let at = -1
  for (const label of labels) {
    const found = text.indexOf(label, at + 1)
    expect(found, `"${label}" after position ${at}`).toBeGreaterThan(at)
    at = found
  }
}

describe('Consultation bill print (§10.1.1)', () => {
  it('shows the blocks and fields in print order, from the stored amounts', () => {
    render(<ConsultationBillPrint data={consultation} />)
    const sheet = screen.getByRole('article', { name: 'Consultation bill' })
    expect(sheet).toHaveAttribute('data-paper', 'A4')
    expect(sheet).toHaveAttribute('data-page-numbers')
    inOrder(sheet, [
      'Test Clinic Trivandrum', 'OP / CONSULTATION BILL',
      'Patient', 'Patient ID', 'Name', 'Age and sex', 'Address', 'Contact number',
      'Visit', 'OP number', 'Bill number', 'Date', 'Department', 'Doctor', 'Consultation type',
      'Charges', 'Registration fee', 'SAC 999311', 'Consultation charge', 'SAC 999312',
      'Tax', 'CGST (9%)', 'SGST (9%)', 'Total GST',
      'Total', 'Total amount', 'Rupees Eight Hundred Twenty Six Only',
      'Payment', 'Cash ₹\u00a0200.00, Test Card ₹\u00a0100.00', 'Balance due', 'Next appointment',
      'Billed by', 'Settled by', 'Prepared by', 'This is a computer-generated document.',
    ])
    expect(within(sheet).getByText('TB1/consultation/2026-27/0001')).toBeInTheDocument()
    expect(within(sheet).getByText('₹ 826.00')).toBeInTheDocument()
    expect(within(sheet).getByText('₹ 762.00')).toBeInTheDocument()
    expect(within(sheet).queryByText('Round-off')).not.toBeInTheDocument()
    expect(within(sheet).queryByText('Cess')).not.toBeInTheDocument()
    expect(within(sheet).getByText('Test declaration text.')).toBeInTheDocument()
  })

  it('says Unpaid with no payment, shows the round-off and cess when stored, and A5 when the setting says so', () => {
    render(<ConsultationBillPrint data={{ ...consultation, paper_size: 'A5', payment: { ...payment, status: 'unpaid', payments: [], received: '0.00', balance_due: '826.00' }, totals: { ...consultation.totals, round_off: '-0.50', cess: '5.00' }, next_appointment: null }} />)
    const sheet = screen.getByRole('article', { name: 'Consultation bill' })
    expect(sheet).toHaveAttribute('data-paper', 'A5')
    expect(within(sheet).getByText('Unpaid')).toBeInTheDocument()
    expect(within(sheet).getByText('Round-off')).toBeInTheDocument()
    expect(within(sheet).getByText('-₹ 0.50')).toBeInTheDocument()
    expect(within(sheet).getByText('Cess')).toBeInTheDocument()
    expect(within(sheet).queryByText('Next appointment')).not.toBeInTheDocument()
  })

  it('stamps DUPLICATE on a copy after the first and CANCELLED with its reason and date, and shows the edit date', () => {
    render(
      <ConsultationBillPrint
        data={{ ...consultation, copy_number: 2, duplicate: true, marks: { duplicate: true, cancelled: { reason: 'Test wrong patient', date: '2026-12-21' }, edited_on: '2026-12-20' } }}
      />,
    )
    expect(screen.getByRole('note', { name: 'DUPLICATE' })).toBeInTheDocument()
    const cancelled = screen.getByRole('note', { name: 'CANCELLED' })
    expect(within(cancelled).getByText(/Test wrong patient/)).toBeInTheDocument()
    expect(within(cancelled).getByText(/21 Dec 2026/)).toBeInTheDocument()
    expect(screen.getByText('Edited on 20 Dec 2026')).toBeInTheDocument()
  })

  it('has no stamp on an original', () => {
    render(<ConsultationBillPrint data={consultation} />)
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
  })
})

describe('Procedure bill print (§10.1.2)', () => {
  it('shows the patient block, the lines with every column, the totals, payments and footer in order', () => {
    render(<ProcedureBillPrint data={procedure} />)
    const sheet = screen.getByRole('article', { name: 'Procedure bill' })
    expect(sheet).toHaveAttribute('data-page-numbers')
    inOrder(sheet, [
      'PROCEDURE BILL',
      'Name', 'Patient ID', 'Age and sex', 'Address', 'Contact', 'OP number', 'Bill number', 'Date', 'Clinic GSTIN',
      'Lines', 'Treatment', 'Comments', 'Type', 'Rate', 'Discount', 'Rate after discount', 'GST %', 'GST amount', 'Total',
      'Totals', 'Total rate', 'Total discount', 'Non-taxable amount', 'Taxable amount', 'CGST (9%)', 'SGST (9%)', 'Total GST', 'Cess', 'Round-off', 'Final amount',
      'Rupees One Thousand Sixty Two Only',
      'Payments received', 'Balance due',
      'Billed by', 'Settled by', 'Prepared by', 'This is a computer-generated document.',
    ])
    const table = within(sheet).getByRole('table', { name: 'Procedure lines' })
    const first = within(table).getAllByRole('row')[1]!
    expect(within(first).getByText('Test Acne Peel')).toBeInTheDocument()
    expect(within(first).getByText(/HSN\/SAC 999722 · Journey: Test Acne · Corporate discount: Test Corporate Plan/)).toBeInTheDocument()
    expect(within(first).getByText('Test comment')).toBeInTheDocument()
    expect(within(first).getByText('Cosmetic')).toBeInTheDocument()
    expect(within(first).getByText('18%')).toBeInTheDocument()
    expect(within(first).getByText('₹ 1,062.00')).toBeInTheDocument()
    expect(within(sheet).getByText('00TESTGSTIN00Z0', { selector: 'dd' })).toBeInTheDocument()
  })

  it('is A5 when the print setting says so and says Cancelled on a cancelled bill', () => {
    render(<ProcedureBillPrint data={{ ...procedure, paper_size: 'A5', marks: { duplicate: false, cancelled: { reason: 'Test duplicate entry', date: '2026-12-21' }, edited_on: null } }} />)
    expect(screen.getByRole('article', { name: 'Procedure bill' })).toHaveAttribute('data-paper', 'A5')
    expect(screen.getByRole('note', { name: 'CANCELLED' })).toBeInTheDocument()
    expect(screen.queryByRole('note', { name: 'DUPLICATE' })).not.toBeInTheDocument()
  })

  it('shows an empty bill without breaking', () => {
    render(<ProcedureBillPrint data={{ ...procedure, lines: [], payment: { ...payment, status: 'unpaid', payments: [] } }} />)
    expect(screen.getByText('No lines.')).toBeInTheDocument()
    expect(screen.getByText('Unpaid')).toBeInTheDocument()
  })
})

describe('Consolidated bill print (§10.1.4)', () => {
  it('shows patient, consultation, procedures with journeys, pharmacy, the total to pay and the footer in order', () => {
    render(<ConsolidatedBillPrint data={consolidated} />)
    const sheet = screen.getByRole('article', { name: 'Consolidated bill' })
    expect(sheet).toHaveAttribute('data-page-numbers')
    inOrder(sheet, [
      'CONSOLIDATED BILL',
      'Patient ID', 'Name', 'Age and sex', 'Address', 'Contact', 'Date',
      'Consultation', 'Consultation type', 'Consultation charge', 'Department', 'Doctor', 'Registration charge', 'SGST', 'CGST',
      'Procedures', 'Procedure', 'Type', 'Rate', 'Discount', 'After discount', 'GST %', 'GST', 'Total', 'Comments', 'Total discount',
      'Pharmacy', 'No medicines billed.',
      'Total amount to pay', 'Rupees One Thousand Eight Hundred Eighty Eight Only',
      'Test declaration text.', 'Test terms text.',
    ])
    expect(within(sheet).getByText(/Journey: Test Acne/)).toBeInTheDocument()
    expect(within(sheet).getByText('₹ 1,888.00')).toBeInTheDocument()
    expect(within(sheet).queryByText('Bill number')).not.toBeInTheDocument()
  })

  it('says so when no procedure is billed and stamps a duplicate', () => {
    render(<ConsolidatedBillPrint data={{ ...consolidated, paper_size: 'A5', procedures: { lines: [], total_discount: '0.00' }, marks: { duplicate: true, cancelled: null, edited_on: null } }} />)
    expect(screen.getByText('No procedures billed.')).toBeInTheDocument()
    expect(screen.getByRole('article', { name: 'Consolidated bill' })).toHaveAttribute('data-paper', 'A5')
    expect(screen.getByRole('note', { name: 'DUPLICATE' })).toBeInTheDocument()
  })
})

// --- The print page and the actions that open it --------------------------------------------------------------

const signedIn = (permissions: string[]): FakeRoute => on('POST', '/auth/refresh', () => json(200, token({ ...ME, permissions })))

describe('Print page and Print / Download actions', () => {
  beforeEach(() => {
    vi.spyOn(window, 'print').mockImplementation(() => {})
  })
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('Print records one copy, opens the page with its number and asks the browser to print once', async () => {
    const fetchMock = fakeFetch(
      signedIn(['billing.print']),
      on('POST', '/billing/prints', () => json(200, { ...procedure, copy_number: 1 })),
    )
    function Opener() {
      return <PrintDocumentActions kind="procedure_bill" id={7} />
    }
    const client = makeQueryClient()
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/start']}>
          <Routes>
            <Route path="/start" element={<Opener />} />
            <Route path="/reception/billing/print/:kind/:id" element={<PrintPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await userEvent.click(screen.getByRole('button', { name: 'Print' }))
    expect(await screen.findByRole('article', { name: 'Procedure bill' })).toBeInTheDocument()
    const posts = fetchMock.mock.calls.filter(([url, init]) => String(url) === '/api/v1/billing/prints' && (init as RequestInit).method === 'POST')
    expect(posts).toHaveLength(1)
    expect(JSON.parse(String((posts[0]![1] as RequestInit).body))).toEqual({ kind: 'procedure_bill', id: 7, purpose: 'print' })
    expect(screen.queryByText('Original')).not.toBeInTheDocument()
    await waitFor(() => expect(window.print).toHaveBeenCalledTimes(1))
  })

  it('a download says to choose Save as PDF and a later copy says duplicate', async () => {
    fakeFetch(
      signedIn(['billing.print']),
      on('POST', '/billing/prints', () => json(200, { ...consultation, copy_number: 2, duplicate: true, marks: { ...consultation.marks, duplicate: true } })),
    )
    renderApp('/reception/billing/print/consultation_bill/7?copy=2&purpose=download')
    expect(await screen.findByRole('article', { name: 'Consultation bill' })).toBeInTheDocument()
    expect(screen.getByText(/Save as PDF/)).toBeInTheDocument()
    expect(screen.getByText('Copy 2 (duplicate)')).toBeInTheDocument()
    expect(screen.getByRole('note', { name: 'DUPLICATE' })).toBeInTheDocument()
  })

  it('shows the refusal of the server and offers a retry', async () => {
    fakeFetch(
      signedIn(['billing.print']),
      on('POST', '/billing/prints', () => json(409, { error: { code: 'no_bills_to_print', message: 'This visit has no bill to print.', field: null, request_id: 'r1' } })),
    )
    renderApp('/reception/billing/print/consolidated_bill/9')
    expect(await screen.findByText('This visit has no bill to print.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Try again|Retry/ })).toBeInTheDocument()
    expect(window.print).not.toHaveBeenCalled()
  })

  it('an unknown print is not offered and records nothing', async () => {
    const fetchMock = fakeFetch(signedIn(['billing.print']))
    renderApp('/reception/billing/print/nonsense/9')
    expect(await screen.findByText('This print is not available')).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/billing/prints'))).toBe(false)
  })

  it('needs the print right', async () => {
    fakeFetch(signedIn(['billing.view']))
    renderApp('/reception/billing/print/procedure_bill/7')
    expect(await screen.findByText(/not allowed|permission|access/i)).toBeInTheDocument()
  })

  it('shows the error of a failed print on the screen that asked for it', async () => {
    fakeFetch(
      signedIn(['billing.print']),
      on('POST', '/billing/prints', () => json(404, { error: { code: 'not_found', message: 'Record not found.', field: null, request_id: 'r1' } })),
    )
    render(
      <QueryClientProvider client={makeQueryClient()}>
        <MemoryRouter>
          <PrintDocumentActions kind="procedure_bill" id={7} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await userEvent.click(screen.getByRole('button', { name: 'Download' }))
    expect(await screen.findByText('Record not found.')).toBeInTheDocument()
  })
})


// --- Review F1 and F2: copies recorded by the page ----------------------------------------------------------

/** A server that numbers every recorded copy, as the real one does. */
function countingServer(already = 0) {
  let n = already
  const route = on('POST', '/billing/prints', () => {
    n += 1
    return json(200, { ...procedure, copy_number: n, duplicate: n > 1, marks: { ...procedure.marks, duplicate: n > 1 } })
  })
  return { route, count: () => n }
}
const settle = () => new Promise((r) => setTimeout(r, 250))

function History() {
  const navigate = useNavigate()
  return (
    <>
      <button onClick={() => void navigate(-1)}>history back</button>
      <button onClick={() => void navigate(1)}>history forward</button>
    </>
  )
}
function harness(strict = false) {
  const tree = (
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={['/start']}>
        <History />
        <Routes>
          <Route path="/start" element={<PrintDocumentActions kind="procedure_bill" id={7} />} />
          <Route path="/reception/billing/print/:kind/:id" element={<PrintPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  )
  return render(strict ? <StrictMode>{tree}</StrictMode> : tree)
}

describe('Copies recorded by the print page (review F1, F2)', () => {
  beforeEach(() => {
    vi.spyOn(window, 'print').mockImplementation(() => {})
  })
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('a direct open records exactly one copy and prints once', async () => {
    const server = countingServer()
    fakeFetch(signedIn(['billing.print']), server.route)
    renderApp('/reception/billing/print/procedure_bill/7')
    expect(await screen.findByRole('article', { name: 'Procedure bill' })).toBeInTheDocument()
    await settle()
    expect(server.count()).toBe(1)
    expect(window.print).toHaveBeenCalledTimes(1)
  })

  it('a reload at ?copy=1 with an empty cache records exactly one more copy, even when the server already holds copies', async () => {
    const server = countingServer(3) // copies 1 to 3 exist; the reload makes copy 4, which differs from the address
    fakeFetch(signedIn(['billing.print']), server.route)
    renderApp('/reception/billing/print/procedure_bill/7?copy=1&purpose=print')
    expect(await screen.findByText('Copy 4 (duplicate)')).toBeInTheDocument()
    await settle()
    expect(server.count()).toBe(4)
    expect(window.print).toHaveBeenCalledTimes(1)
  })

  it('Print from a screen records one copy, also under StrictMode', async () => {
    const server = countingServer()
    fakeFetch(signedIn(['billing.print']), server.route)
    harness(true)
    await userEvent.click(screen.getByRole('button', { name: 'Print' }))
    expect(await screen.findByRole('article', { name: 'Procedure bill' })).toBeInTheDocument()
    await settle()
    expect(server.count()).toBe(1)
    expect(window.print).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('note', { name: 'DUPLICATE' })).not.toBeInTheDocument()
  })

  it('Back then Forward is a new opening: a new copy, DUPLICATE, printed again', async () => {
    const server = countingServer()
    fakeFetch(signedIn(['billing.print']), server.route)
    harness()
    await userEvent.click(screen.getByRole('button', { name: 'Print' }))
    await screen.findByRole('article', { name: 'Procedure bill' })
    await userEvent.click(screen.getByRole('button', { name: 'history back' }))
    await userEvent.click(screen.getByRole('button', { name: 'history forward' }))
    expect(await screen.findByRole('note', { name: 'DUPLICATE' })).toBeInTheDocument()
    await waitFor(() => expect(window.print).toHaveBeenCalledTimes(2))
    expect(server.count()).toBe(2)
  })

  it("the page's own Print button records a new copy that shows DUPLICATE before it is printed", async () => {
    const server = countingServer()
    fakeFetch(signedIn(['billing.print']), server.route)
    const marked: boolean[] = []
    vi.mocked(window.print).mockImplementation(() => {
      marked.push(screen.queryByRole('note', { name: 'DUPLICATE' }) !== null)
    })
    renderApp('/reception/billing/print/procedure_bill/7')
    await screen.findByRole('article', { name: 'Procedure bill' })
    await waitFor(() => expect(window.print).toHaveBeenCalledTimes(1))
    await userEvent.click(screen.getByRole('button', { name: 'Print' }))
    await waitFor(() => expect(window.print).toHaveBeenCalledTimes(2))
    expect(marked).toEqual([false, true])
    expect(server.count()).toBe(2)
    expect(screen.getByText('Copy 2 (duplicate)')).toBeInTheDocument()
  })
})

// --- Review F3: the clinic logo -----------------------------------------------------------------------------

describe('The clinic logo (review F3)', () => {
  beforeEach(() => {
    vi.spyOn(window, 'print').mockImplementation(() => {})
  })
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })
  const withLogo = { ...procedure, header: { ...procedure.header, logo_url: '/api/v1/files/content/test-token', logo_expires_in: 900 } }

  it('draws the logo from the server link in the header', () => {
    render(<ProcedureBillPrint data={withLogo} />)
    expect(screen.getByRole('img', { name: 'Clinic logo' })).toHaveAttribute('src', '/api/v1/files/content/test-token')
  })

  it('draws no image when there is no logo', () => {
    render(<ProcedureBillPrint data={{ ...procedure, header: { ...procedure.header, logo_url: null } }} />)
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
  })

  it('opens the print dialog only after the logo has loaded', async () => {
    fakeFetch(signedIn(['billing.print']), on('POST', '/billing/prints', () => json(200, withLogo)))
    renderApp('/reception/billing/print/procedure_bill/7')
    const logo = await screen.findByRole('img', { name: 'Clinic logo' })
    await settle()
    expect(window.print).not.toHaveBeenCalled()
    fireEvent.load(logo)
    await waitFor(() => expect(window.print).toHaveBeenCalledTimes(1))
  })

  it('opens the print dialog when the logo fails to load', async () => {
    fakeFetch(signedIn(['billing.print']), on('POST', '/billing/prints', () => json(200, withLogo)))
    renderApp('/reception/billing/print/procedure_bill/7')
    fireEvent.error(await screen.findByRole('img', { name: 'Clinic logo' }))
    await waitFor(() => expect(window.print).toHaveBeenCalledTimes(1))
  })
})

// --- Review F4, F5, F6: what the sheets show ----------------------------------------------------------------

describe('Payments, refunds, cess and round-off on the sheets (review F4 to F6)', () => {
  const split = { ...payment, status: 'part_paid', received: '300.00', balance_due: '0.00', payments: [{ allocation_id: 9, receipt_number: 'TB1/RC/2026-27/0009', date: '2026-12-21', applied: '300.00', whole: false, payment_amount: '1000.00', modes: [{ mode: 'Cash', amount: '1000.00' }] }] }
  const refunded = { ...payment, status: 'unpaid', received: '0.00', balance_due: '1062.00', refunds: [{ refund_number: 'TB1/RC/2026-27/0010', date: '2026-12-21', amount: '100.00', mode: 'Cash' }] }

  it.each([
    ['consultation', (d: BillPrint) => <ConsultationBillPrint data={d} />, consultation],
    ['procedure', (d: BillPrint) => <ProcedureBillPrint data={d} />, procedure],
  ])('the %s bill shows the amount applied to this bill, not the payment', (_name, view, data) => {
    render(view({ ...data, payment: split }))
    expect(screen.getByText('Cash ₹ 300.00')).toBeInTheDocument()
    expect(screen.queryByText(/Cash ₹ 1,000\.00/)).not.toBeInTheDocument()
  })

  it.each([
    ['consultation', (d: BillPrint) => <ConsultationBillPrint data={d} />, consultation],
    ['procedure', (d: BillPrint) => <ProcedureBillPrint data={d} />, procedure],
  ])('the %s bill shows refunds, the received amount and the stored status', (_name, view, data) => {
    render(view({ ...data, payment: refunded }))
    expect(screen.getByText(/TB1\/RC\/2026-27\/0010/)).toBeInTheDocument()
    expect(screen.getByText('Cash ₹ 100.00', { exact: false })).toBeInTheDocument()
    expect(screen.getByText('Received')).toBeInTheDocument()
    expect(screen.getByText('Unpaid')).toBeInTheDocument()
  })

  it.each([
    ['consultation', (d: BillPrint) => <ConsultationBillPrint data={d} />, consultation],
    ['procedure', (d: BillPrint) => <ProcedureBillPrint data={d} />, procedure],
  ])('a zero-total %s bill with status paid says Paid, never Unpaid', (_name, view, data) => {
    render(view({ ...data, payment: { ...payment, status: 'paid', received: '0.00', balance_due: '0.00', payments: [], refunds: [] } }))
    expect(screen.getByText('Paid')).toBeInTheDocument()
    expect(screen.queryByText('Unpaid')).not.toBeInTheDocument()
  })

  it('prints the cess percentage and keeps the tax rows keyed apart', () => {
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {})
    const rows = [
      { cgst_pct: '9.000', sgst_pct: '9.000', cess_pct: '2.000', taxable: '100.00', cgst: '9.00', sgst: '9.00' },
      { cgst_pct: '9.000', sgst_pct: '9.000', cess_pct: '5.000', taxable: '200.00', cgst: '18.00', sgst: '18.00' },
    ]
    render(<ConsultationBillPrint data={{ ...consultation, totals: { ...consultation.totals, cess: '15.00', tax_rows: rows } }} />)
    expect(screen.getByText('Cess (2%, 5%)')).toBeInTheDocument()
    expect(errors.mock.calls.filter((c) => String(c[0]).includes('same key'))).toHaveLength(0)
    errors.mockRestore()
  })

  it('the procedure bill prints the cess percentage too', () => {
    render(<ProcedureBillPrint data={{ ...procedure, totals: { ...procedure.totals, cess: '12.00', tax_rows: [{ ...procedure.totals.tax_rows[0]!, cess_pct: '2.000' }] } }} />)
    expect(screen.getByText('Cess (2%)')).toBeInTheDocument()
  })

  it('the consolidated bill prints the round-off when it is not zero, before the total to pay', () => {
    render(<ConsolidatedBillPrint data={{ ...consolidated, round_off: '-0.25' }} />)
    const sheet = screen.getByRole('article', { name: 'Consolidated bill' })
    inOrder(sheet, ['Round-off', '-₹\u00a00.25', 'Total amount to pay'])
    render(<ConsolidatedBillPrint data={{ ...consolidated, round_off: null }} />)
    expect(screen.getAllByText('Round-off')).toHaveLength(1)
  })
})

// --- Verify repair R4: labels, unbroken money, unique keys -------------------------------------------------

describe('Print wording (verify R4)', () => {
  it('shows the clinical type as a label on the procedure and consolidated prints', () => {
    const { unmount } = render(<ProcedureBillPrint data={{ ...procedure, lines: [line({ clinical_type: 'medical' }), line({ no: 2, clinical_type: 'cosmetic' })] }} />)
    const table = within(screen.getByRole('article', { name: 'Procedure bill' })).getByRole('table', { name: 'Procedure lines' })
    expect(within(table).getByText('Medical')).toBeInTheDocument()
    expect(within(table).getByText('Cosmetic')).toBeInTheDocument()
    expect(within(table).queryByText('medical')).not.toBeInTheDocument()
    unmount()
    render(<ConsolidatedBillPrint data={{ ...consolidated, procedures: { ...consolidated.procedures, lines: [{ ...line({ clinical_type: 'medical' }), bill_number: 'TB1/procedure/2026-27/0001' }] } }} />)
    expect(screen.getByText('Medical')).toBeInTheDocument()
    expect(screen.queryByText('medical')).not.toBeInTheDocument()
  })

  it('joins the rupee sign and the digits with a no-break space on the print pages', () => {
    render(<ProcedureBillPrint data={procedure} />)
    const sheet = screen.getByRole('article', { name: 'Procedure bill' })
    expect(sheet.textContent).toContain('₹\u00a01,062.00')
    expect(sheet.textContent ?? '').not.toMatch(/₹ \d/)
  })

  it('keys two payments applied to one bill apart', () => {
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {})
    const twice = {
      ...payment,
      payments: [
        { allocation_id: 1, receipt_number: 'TB1/RC/2026-27/0001', date: '2026-12-21', applied: '100.00', whole: false, payment_amount: '300.00', modes: [{ mode: 'Cash', amount: '300.00' }] },
        { allocation_id: 2, receipt_number: 'TB1/RC/2026-27/0001', date: '2026-12-21', applied: '200.00', whole: false, payment_amount: '300.00', modes: [{ mode: 'Cash', amount: '300.00' }] },
      ],
    }
    render(<ProcedureBillPrint data={{ ...procedure, payment: twice }} />)
    expect(screen.getAllByText(/TB1\/RC\/2026-27\/0001/)).toHaveLength(2)
    expect(errors.mock.calls.filter((c) => String(c[0]).includes('same key'))).toHaveLength(0)
    errors.mockRestore()
  })
})
