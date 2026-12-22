import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Banner, Card, CardBody, CardFoot, CardHead, Panel } from '../../components/ui/Card'
import { Checkbox } from '../../components/ui/Checkbox'
import { CheckGrid } from '../../components/ui/CheckGrid'
import { ChipGroup } from '../../components/ui/ChipGroup'
import { ChoiceGroup } from '../../components/ui/ChoiceGroup'
import { DayGrid } from '../../components/ui/DayGrid'
import { DataTable, GrantMark, GroupRow, HoverRow, NameCell, RowActions, SubText, TableScroll, tableClass, tdClass, thClass } from '../../components/ui/DataTable'
import { AmountList, AmountRow, Detail, DetailList, SummaryBox } from '../../components/ui/Detail'
import { Dialog, ScreenCover } from '../../components/ui/Dialog'
import { SidePanel } from '../../components/ui/SidePanel'
import { FilterBar } from '../../components/ui/FilterBar'
import { FollowUpMark } from '../../components/ui/FollowUpMark'
import { CountDot, NotificationList, type NotificationItem } from '../../components/ui/NotificationList'
import { JourneyCard } from '../../components/ui/JourneyCard'
import { LineGrid } from '../../components/ui/LineGrid'
import { MoneyText } from '../../components/ui/MoneyText'
import { TotalsPanel } from '../../components/ui/TotalsPanel'
import { NoteField } from '../../components/ui/NoteField'
import { StatCard } from '../../components/ui/StatCard'
import { Pager } from '../../components/ui/Pager'
import { QuestionField } from '../../components/ui/QuestionField'
import { NO_ANSWER, type AnswerValue } from '../../components/ui/questionTypes'
import { VersionList } from '../../components/ui/VersionList'
import { ProgressBar } from '../../components/ui/ProgressBar'
import { Timeline } from '../../components/ui/Timeline'
import { PrintActions } from '../../components/ui/PrintActions'
import { PrintMark } from '../../components/ui/PrintMark'
import { MoneyInput } from '../../components/ui/MoneyInput'
import { TotalsBox } from '../../components/ui/TotalsBox'
import { PrintSheet, SheetHeader, SheetSection } from '../../components/ui/PrintSheet'
import { ValueChanges } from '../../components/ui/ValueChanges'
import { Icon } from '../../components/ui/Icon'
import { Badge, BrandLockup, Emphasis, Footnote, FormTitle, Hint, Lead, Note, PageHeader } from '../../components/ui/Misc'
import { Select } from '../../components/ui/Select'
import { SettingRow, SettingText } from '../../components/ui/SettingRow'
import { SideList } from '../../components/ui/SideList'
import { Switch } from '../../components/ui/Switch'
import { Tabs } from '../../components/ui/Tabs'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { controlClass, FieldLabel, TextArea, TextField } from '../../components/ui/TextField'
import { matchesSearch } from '../../lib/search'

type Sample = { id: number; name: string; code: string; active: boolean }
const SAMPLE_NOTES: NotificationItem[] = [
  { id: 1, title: 'A sample approval is waiting', kind_label: 'Approval waiting', link: '/dev/ui', created_at: '2026-12-16T04:30:00Z', is_read: false },
  { id: 2, title: 'A sample item is running low', kind_label: 'Low stock', link: null, created_at: '2026-12-15T09:10:00Z', is_read: true },
]

const SAMPLES: Sample[] = [
  { id: 1, name: 'Sample one', code: 'S1', active: true },
  { id: 2, name: 'Sample two', code: 'S2', active: true },
  { id: 3, name: 'Sample three', code: 'S3', active: false },
]

// Development only: every shared component in one place, to check the look against the approved
// prototype at desktop, tablet and mobile widths before screens use it. Invented text only.
export function GalleryPage() {
  const [busy, setBusy] = useState(false)
  const [search, setSearch] = useState('')
  const [amount, setAmount] = useState('1500.50')
  const [filter, setFilter] = useState('all')
  const [dialog, setDialog] = useState(false)
  const [fullDialog, setFullDialog] = useState(false)
  const [sidePanel, setSidePanel] = useState(false)
  const [sampleDirty, setSampleDirty] = useState(false)
  const [cover, setCover] = useState(false)
  const [areas, setAreas] = useState<number[]>([2])
  const [yesNo, setYesNo] = useState<AnswerValue>(NO_ANSWER)
  const [single, setSingle] = useState<AnswerValue>(NO_ANSWER)
  const [version, setVersion] = useState<string | number>(2)
  const [chips, setChips] = useState<number[]>([2])
  const [draft, setDraft] = useState('Sample note text')
  const [notes, setNotes] = useState(SAMPLE_NOTES)
  const [samplePage, setSamplePage] = useState(1)
  const [shownValues, setShownValues] = useState(false)
  const [sampleLines, setSampleLines] = useState([{ id: 1, item: 'Sample cream', quantity: '10' }, { id: 2, item: 'Sample gloves', quantity: '100' }])
  const [on, setOn] = useState(false)
  const rows = SAMPLES.filter(
    (r) => matchesSearch(search, r.name, r.code) && (filter === 'all' || (filter === 'off' ? !r.active : r.active)),
  )
  return (
    <>
      <PageHeader
        title="UI gallery"
        description="Shared components from the approved prototype. Development build only."
        actions={
          <>
            <Button icon="plus">Secondary</Button>
            <Button variant="primary" busy={busy} onClick={() => { setBusy(true); setTimeout(() => setBusy(false), 1200) }}>
              Primary action
            </Button>
          </>
        }
      />
      <Card>
        <CardHead title="Buttons" />
        <CardBody className="flex flex-wrap gap-2">
          <Button variant="primary">Primary</Button>
          <Button>Default</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="danger">Danger</Button>
          <Button size="sm">Small</Button>
          <Button size="big" variant="primary">Big</Button>
          <Button disabled>Disabled</Button>
          <Button busy>Busy</Button>
        </CardBody>
      </Card>
      <div className="grid gap-[18px] xl:grid-cols-2">
        <Card>
          <CardHead title="Form fields" />
          <CardBody className="grid gap-4 md:grid-cols-2">
            <TextField label="Full name" required placeholder="As on the ID card" />
            <TextField label="Mobile" inputMode="numeric" hint="10 digits" />
            <TextField label="With an error" defaultValue="12" error="Enter a 10-digit mobile number" />
            <TextField label="Disabled" disabled defaultValue="Read only" />
          </CardBody>
          <CardFoot>
            <Button>Cancel</Button>
            <Button variant="primary">Save</Button>
          </CardFoot>
        </Card>
        <Card>
          <CardHead title="Status badges and notes" />
          <CardBody className="flex flex-col gap-3">
            <div className="flex flex-wrap gap-2">
              <Badge tone="grey">Draft</Badge>
              <Badge tone="amber">Waiting</Badge>
              <Badge tone="blue">In progress</Badge>
              <Badge tone="green">Done</Badge>
              <Badge tone="rose">Cancelled</Badge>
              <Badge tone="teal">Confirmed</Badge>
            </div>
            <Note>An amber note asks for attention.</Note>
            <Note tone="info">A blue note gives information.</Note>
            <Note tone="ok">A green note confirms a result.</Note>
            <Note tone="error">A rose note reports an error.</Note>
          </CardBody>
        </Card>
      </div>
      <div className="grid gap-[18px] xl:grid-cols-3">
        <Card>
          <CardHead title="Loading" />
          <LoadingState />
        </Card>
        <Card>
          <CardHead title="Empty" />
          <EmptyState title="No records yet" action={<Button size="sm">Add the first</Button>}>
            Records you add appear here.
          </EmptyState>
        </Card>
        <Card>
          <CardHead title="Error" />
          <ErrorState message="Cannot reach the server." onRetry={() => undefined} />
        </Card>
      </div>
      <Card>
        <CardHead title="Filter bar" />
        <FilterBar
          searchLabel="Search samples"
          search={search}
          onSearch={setSearch}
          chips={[
            { value: 'all', label: 'All', count: SAMPLES.length },
            { value: 'on', label: 'Active', count: SAMPLES.filter((r) => r.active).length },
            { value: 'off', label: 'Inactive', count: SAMPLES.filter((r) => !r.active).length },
          ]}
          filter={filter}
          onFilter={setFilter}
          shown={rows.length}
          unit={['sample', 'samples']}
        />
      </Card>
      <Card>
        <CardHead title="Data table" />
        <DataTable
          label="Sample rows"
          rows={rows}
          rowKey={(r) => r.id}
          muted={(r) => !r.active}
          empty={<EmptyState title="Nothing matches">Change the search or the filter.</EmptyState>}
          columns={[
            { key: 'name', header: 'Name', cell: (r) => <NameCell name={r.name} sub={r.code} /> },
            { key: 'status', header: 'Status', cell: (r) => <Badge tone={r.active ? 'teal' : 'grey'}>{r.active ? 'Active' : 'Inactive'}</Badge> },
            {
              key: 'actions',
              header: 'Actions',
              hideHeader: true,
              align: 'right',
              cell: (r) => (
                <RowActions>
                  <Button size="sm" aria-label={`Edit ${r.name}`}>
                    Edit
                  </Button>
                </RowActions>
              ),
            },
          ]}
        />
      </Card>
      <div className="grid gap-[18px] xl:grid-cols-2">
        <Card>
          <CardHead title="Checkbox and select" />
          <CardBody className="flex flex-col gap-4">
            <div className="flex flex-wrap gap-4">
              <Checkbox label="Sample choice" defaultChecked />
              <Checkbox label="Disabled choice" disabled />
            </div>
            <ChoiceGroup legend="Choice group" error="Pick at least one">
              <Checkbox variant="chip" label="Chip choice" defaultChecked />
              <Checkbox variant="chip" label="Another chip" />
            </ChoiceGroup>
            <Hint>A hint: a short muted line of help.</Hint>
            <Select
              label="Sample list"
              hint="Pick one"
              options={[
                { value: 'a', label: 'First option' },
                { value: 'b', label: 'Second option' },
              ]}
            />
          </CardBody>
        </Card>
        <Card>
          <CardHead title="Dialog" />
          <CardBody>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => setDialog(true)}>Open a dialog</Button>
              <Button onClick={() => setFullDialog(true)}>Open the full-width dialog</Button>
            </div>
          </CardBody>
        </Card>
      </div>
      <Card>
        <CardHead title="Side panel" />
        <CardBody>
          <p className="m-0 mb-3 text-muted">The window for an add or edit form; it opens from the right. Type in the field, then close it to see the question about unsaved changes.</p>
          <Button onClick={() => setSidePanel(true)}>Open a side panel</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Grid with groups" />
        <TableScroll>
          <table aria-label="Sample grid" className={tableClass}>
            <thead>
              <tr>
                <th scope="col" className={`${thClass} text-left`}>Item</th>
                <th scope="col" className={`${thClass} text-center`}>Column A</th>
                <th scope="col" className={`${thClass} text-center`}>Column B</th>
              </tr>
            </thead>
            <tbody>
              <GroupRow title="Sample group" span={3} />
              <HoverRow>
                <td className={tdClass}><SubText text="Sample item" sub="sample.code" /></td>
                <td className={`${tdClass} text-center`}><GrantMark on /></td>
                <td className={`${tdClass} text-center`}><GrantMark on={false} /></td>
              </HoverRow>
              <HoverRow>
                <td className={tdClass}><SubText narrow text="₹ 1,000.00" sub="Narrow sub-line" /></td>
                <td className={`${tdClass} text-center`}><GrantMark on={false} /></td>
                <td className={`${tdClass} text-center`}><GrantMark on /></td>
              </HoverRow>
            </tbody>
          </table>
        </TableScroll>
      </Card>
      <div className="grid gap-[18px] xl:grid-cols-2">
        <Card>
          <CardHead title="Notification list and count" />
          <CardBody className="flex flex-col items-start gap-4">
            <span className="relative inline-flex">
              <Button size="sm" variant="ghost" aria-label={`Sample bell, ${notes.filter((n) => !n.is_read).length} unread`}>
                <Icon name="bell" />
                <CountDot count={notes.filter((n) => !n.is_read).length} />
              </Button>
            </span>
            <NotificationList
              items={notes}
              unread={notes.filter((n) => !n.is_read).length}
              onRead={(n) => setNotes((all) => all.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)))}
              onReadAll={() => setNotes((all) => all.map((x) => ({ ...x, is_read: true })))}
              onOpen={() => undefined}
              when={(iso) => iso.slice(0, 16).replace('T', ' ')}
            />
          </CardBody>
        </Card>
        <Card>
          <CardHead title="Values before and after, detail row and pager" />
          <DataTable
            label="Sample changes"
            rows={[{ id: 1, what: 'Sample record changed' }]}
            rowKey={(r) => r.id}
            detail={() =>
              shownValues ? (
                <ValueChanges label="Sample values" before={{ name: 'Old sample', code: 'S1' }} after={{ name: 'New sample', code: 'S1' }} />
              ) : null
            }
            columns={[
              { key: 'what', header: 'Change', cell: (r) => r.what },
              {
                key: 'values',
                header: 'Values',
                hideHeader: true,
                align: 'right',
                cell: () => (
                  <Button size="sm" variant="ghost" aria-expanded={shownValues} onClick={() => setShownValues((v) => !v)}>
                    {shownValues ? 'Hide values' : 'Values'}
                  </Button>
                ),
              },
            ]}
          />
          <Pager page={samplePage} pageSize={50} total={120} onPage={setSamplePage} />
        </Card>
        <Card>
          <CardHead title="Journey card, progress bar and timeline" />
          <CardBody className="flex flex-col gap-4">
            <JourneyCard
              label="Open sample journey"
              title="Sample treatment"
              subtitle="Sample category"
              status={<Badge tone="green">Active</Badge>}
              progress={<ProgressBar name="Sample progress" value={3} max={6} label="3 of 6 sessions" />}
              lines={['Dr. Sample', 'Next 22 Dec 2026 09:00']}
              onOpen={() => {}}
            />
            <JourneyCard label="Open selected sample journey" title="Selected sample" status={<Badge tone="amber">On hold</Badge>} selected onOpen={() => {}} />
            <Timeline
              label="Sample journey timeline"
              items={[
                { key: 1, time: '12 Dec 2026, 10:30 am', label: 'Session completed', detail: 'Sample Person' },
                { key: 2, time: '05 Nov 2026, 09:00 am', label: 'Journey started' },
              ]}
            />
          </CardBody>
        </Card>
        <Card>
          <CardHead title="Switch and tabs" />
          <CardBody className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-4">
              <Switch label="Sample switch" checked={on} onChange={(e) => setOn(e.target.checked)} />
              <Switch label="Disabled switch" disabled defaultChecked />
            </div>
            <Tabs
              label="Sample tabs"
              current="first"
              items={[
                { key: 'first', label: 'First tab', to: '/dev/ui' },
                { key: 'second', label: 'Second tab', to: '/dev/ui?tab=second' },
                { key: 'third', label: 'Third tab', to: '/dev/ui?tab=third' },
              ]}
            />
            <TextArea label="Text area" hint="Several lines" defaultValue="Sample line one" />
          </CardBody>
        </Card>
        <Card>
          <CardHead title="Follow-up marker and tab count" />
          <CardBody className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-3">
              <FollowUpMark followUpId={1} />
              <Hint>Shown on an appointment or a visit that was booked from a follow-up.</Hint>
            </div>
            <Tabs
              label="Counted tabs"
              current="due"
              items={[
                { key: 'due', label: 'Counted tab', count: 4, to: '/dev/ui' },
                { key: 'later', label: 'Other counted tab', count: 0, to: '/dev/ui?tab=later' },
              ]}
            />
          </CardBody>
        </Card>
        <Card>
          <CardHead title="Setting rows" />
          <CardBody>
            <SettingRow label="Sample on/off" help="A switch row saves at once." meta="Default: Off · Not changed" size="switch">
              <Switch label="Sample on/off" />
            </SettingRow>
            <SettingRow label="Sample number" help="Saved when the field is left." meta="Default: 5 · Changed by Sample Person" size="sm">
              <TextField label="Sample number" hideLabel type="number" defaultValue={6} />
            </SettingRow>
            <SettingRow label="Sample choice" help="A list of choices." badge={<Badge>Later stage</Badge>} meta="Default: A4">
              <Select label="Sample choice" hideLabel disabled options={[{ value: 'a4', label: 'A4' }]} />
            </SettingRow>
            <SettingRow label="Sample server value" help="Read for the whole server." badge={<Badge tone="blue">Set by the server installation</Badge>}>
              <SettingText>10</SettingText>
            </SettingRow>
          </CardBody>
        </Card>
      </div>
      <Card>
        <CardHead title="Side list" />
        <CardBody className="max-w-[320px]">
          <SideList
            label="Sample side list"
            current="one"
            groups={[
              { title: 'First group', items: [{ key: 'one', label: 'Sample list one', count: 4, to: '/dev/ui' }, { key: 'two', label: 'Sample list two', count: 0, to: '/dev/ui' }] },
              { title: 'Second group', items: [{ key: 'three', label: 'Sample list three', count: 12, to: '/dev/ui' }] },
            ]}
          />
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Panel, banner and form text" />
        <CardBody className="flex flex-col gap-4">
          <Banner title="Welcome, Sample" description="Sample Branch · SB1" />
          <Panel>
            <EmptyState title="Inside a panel">A bordered area without fill or shadow.</EmptyState>
          </Panel>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="flex flex-col gap-2">
              <BrandLockup name="Sample Product" tagline="A sample line" />
              <FormTitle id="gallery-form-title">Form title</FormTitle>
              <Lead className="m-0">
                A muted lead line with an <Emphasis>emphasised word</Emphasis>.
              </Lead>
              <Footnote className="m-0">A footnote under a form.</Footnote>
            </div>
            <div className="flex flex-col gap-3">
              <FormTitle icon="lock">Title with an icon</FormTitle>
              <FieldLabel htmlFor="gallery-plain-input">A field label</FieldLabel>
              <input id="gallery-plain-input" className={controlClass} />
              <Button onClick={() => setCover(true)}>Open a screen cover</Button>
            </div>
          </div>
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Labelled values, amounts and summary box" />
        <CardBody className="flex flex-col gap-4">
          <SummaryBox label="Sample summary">
            <DetailList>
              <Detail label="Sample label">Sample value</Detail>
              <Detail label="Empty value" />
              <Detail label="Wide value" wide>
                A longer value that spans both columns.
              </Detail>
            </DetailList>
            <AmountList>
              <AmountRow label="Sample charge">₹ 500.00</AmountRow>
              <AmountRow label="Waived charge" note="Sample note">
                ₹ 0.00
              </AmountRow>
            </AmountList>
          </SummaryBox>
          <Note label="Sample labelled note">A note that names its group.</Note>
        </CardBody>
      </Card>
      <Card>
        <CardHead
          title="Print sheet"
          actions={
            <Button size="sm" icon="file" onClick={() => window.print()}>
              Print the sample
            </Button>
          }
        />
        <CardBody>
          <PrintSheet label="Sample print sheet" paper="A5">
            <SheetHeader>
              <b>Sample Clinic</b>
              <span className="text-muted">1 Sample Road · 0000 000000</span>
            </SheetHeader>
            <SheetSection title="Sample slip">
              <p className="m-0">Only the sheet reaches the paper; the page around it is left out when printing.</p>
            </SheetSection>
          </PrintSheet>
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Print marks and actions" />
        <CardBody>
          <div className="flex flex-wrap items-center gap-4">
            <PrintMark kind="duplicate" />
            <PrintMark kind="cancelled">Sample reason · 21 Dec 2026</PrintMark>
            <PrintMark kind="reopened" />
          </div>
          <PrintActions label="sample bill" onPrint={() => undefined} />
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Money input and totals" />
        <CardBody>
          <div className="grid gap-4 md:grid-cols-2">
            <MoneyInput label="Sample amount" hint="Digits and at most two decimal places" value={amount} onChange={setAmount} />
            <TotalsBox
              label="Sample totals"
              rows={[{ label: 'Taxable', amount: '2380.95' }, { label: 'CGST', amount: '59.52' }, { label: 'SGST', amount: '59.53' }]}
              roundOff="-0.50"
              total="2500.00"
              words="Rupees Two Thousand Five Hundred Only"
            />
          </div>
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Day grid" />
        <DayGrid
          label="Sample day"
          columns={[
            { key: 1, title: 'Dr. Sample' },
            { key: 2, title: 'Dr. Example' },
          ]}
          rows={[
            { key: '09:00', label: '09:00' },
            { key: '09:15', label: '09:15' },
            { key: '09:30', label: '09:30' },
          ]}
          cells={(row, column) => {
            const id = `${column.key}@${row.key}`
            if (id === '1@09:00')
              return [{ key: 'a', kind: 'booked', tone: 'teal', label: 'Appointment 09:00, Scheduled, Sample Person', children: <><b className="block">Sample Person</b>Consultation</>, onSelect: () => undefined }]
            if (id === '1@09:15') return [{ key: 'f', kind: 'free', label: 'Book Dr. Sample at 09:15', children: '+ Book', onSelect: () => undefined }]
            if (id === '1@09:30') return [{ key: 'p', kind: 'past', label: '09:30 has passed', children: 'Past' }]
            if (id === '2@09:00') return [{ key: 'b', kind: 'blocked', label: '09:00 blocked: Leave', children: 'Leave' }]
            if (id === '2@09:15')
              return [{ key: 'c', kind: 'booked', tone: 'amber', label: 'Appointment 09:15, Arrived, Sample Visitor', children: <><b className="block">Sample Visitor</b>Arrived</>, onSelect: () => undefined }]
            return []
          }}
        />
      </Card>
      <Card>
        <CardHead title="Check grid, question field and version list" />
        <CardBody className="grid gap-5 md:grid-cols-2">
          <CheckGrid
            legend="Sample areas"
            options={[
              { id: 1, label: 'Sample forehead' },
              { id: 2, label: 'Sample cheeks' },
              { id: 3, label: 'Sample old area', inactive: true },
            ]}
            selected={areas}
            onChange={setAreas}
          />
          <QuestionField
            question={{ id: 1, text: 'Sample yes or no question', kind: 'yes_no', required: true, is_active: true, options: [] }}
            value={yesNo}
            onChange={setYesNo}
          />
          <QuestionField
            question={{
              id: 2,
              text: 'Sample single choice question',
              kind: 'single_choice',
              required: false,
              is_active: true,
              options: [
                { id: 1, label: 'Sample first', is_active: true },
                { id: 2, label: 'Sample second', is_active: true },
                { id: 3, label: 'Sample retired', is_active: false },
              ],
            }}
            value={single}
            onChange={setSingle}
          />
          <VersionList
            label="Sample versions"
            selected={version}
            onSelect={setVersion}
            items={[
              { key: 2, title: 'Version 2', sub: 'by Sample Doctor · 19 Dec 2026', badge: 'Current' },
              { key: 1, title: 'Version 1', sub: 'by Sample Reception · 18 Dec 2026' },
            ]}
          />
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Line grid, totals panel and money text" />
        <LineGrid
          label="Sample invoice lines"
          columns={[
            { key: 'item', header: 'Item' },
            { key: 'quantity', header: 'Quantity' },
            { key: 'amount', header: 'Amount', align: 'right' },
          ]}
          rows={sampleLines}
          rowKey={(r) => r.id}
          cell={(r, i, column) =>
            column === 'item' ? (
              <TextField hideLabel label={`Item, line ${i + 1}`} value={r.item} onChange={(e) => setSampleLines((rows) => rows.map((x) => (x.id === r.id ? { ...x, item: e.target.value } : x)))} />
            ) : column === 'quantity' ? (
              <TextField hideLabel label={`Quantity, line ${i + 1}`} value={r.quantity} onChange={(e) => setSampleLines((rows) => rows.map((x) => (x.id === r.id ? { ...x, quantity: e.target.value } : x)))} />
            ) : (
              <MoneyText value={i === 0 ? '1234567.5' : null} />
            )
          }
          onAdd={() => setSampleLines((rows) => [...rows, { id: Math.max(0, ...rows.map((x) => x.id)) + 1, item: '', quantity: '' }])}
          onRemove={(i) => setSampleLines((rows) => rows.filter((_, k) => k !== i))}
          removeLabel={(i) => `Remove sample line ${i + 1}`}
        />
        <CardBody className="flex justify-end">
          <TotalsPanel
            label="Sample invoice totals"
            lines={[
              { label: 'Taxable', value: '190.00' },
              { label: 'CGST', value: '11.40', note: '6%' },
              { label: 'SGST', value: '11.40', note: '6%' },
              { label: 'Round-off', value: '0.20' },
            ]}
            total={{ label: 'Total', value: '213.00' }}
          />
        </CardBody>
      </Card>
      <Card>
        <CardHead title="Consultation parts" />
        <CardBody className="flex flex-col gap-5">
          <div className="grid gap-3 md:grid-cols-4">
            <StatCard label="Sample count" value={4} note="Longest 25 min" tone="amber" />
            <StatCard label="Sample seen" value={12} tone="teal" />
          </div>
          <ChipGroup
            label="Sample chips"
            options={[
              { id: 1, label: 'Sample acne' },
              { id: 2, label: 'Sample melasma' },
              { id: 3, label: 'Sample old keyword', inactive: true },
            ]}
            selected={chips}
            onChange={setChips}
            hint="Chips toggle; a value no longer in use is marked."
          />
          <NoteField
            label="Sample note"
            value={draft}
            onChange={setDraft}
            savedNumber={2}
            reviewed={false}
            dirty={draft !== 'Sample note text'}
            onSave={() => setDraft('Sample note text')}
            onDiscard={() => setDraft('Sample note text')}
            onReview={() => undefined}
            versionCount={1}
            onShowVersions={() => undefined}
          />
        </CardBody>
      </Card>
      {cover ? (
        <ScreenCover labelledBy="gallery-cover-title">
          <Card className="w-full max-w-[380px] p-6">
            <FormTitle id="gallery-cover-title" icon="lock" className="mb-3">
              Sample cover
            </FormTitle>
            <Button onClick={() => setCover(false)}>Close the cover</Button>
          </Card>
        </ScreenCover>
      ) : null}
      {dialog ? (
        <Dialog
          title="Sample dialog"
          onClose={() => setDialog(false)}
          footer={
            <>
              <Button onClick={() => setDialog(false)}>Cancel</Button>
              <Button variant="primary" onClick={() => setDialog(false)}>
                Save
              </Button>
            </>
          }
        >
          <TextField label="Sample field" />
        </Dialog>
      ) : null}
      {sidePanel ? (
        <SidePanel
          title="Sample side panel"
          dirty={sampleDirty}
          onClose={() => {
            setSidePanel(false)
            setSampleDirty(false)
          }}
          footer={
            <>
              <Button onClick={() => setSidePanel(false)}>Cancel</Button>
              <Button variant="primary" onClick={() => setSidePanel(false)}>
                Save
              </Button>
            </>
          }
        >
          <TextField label="Sample panel field" onChange={() => setSampleDirty(true)} />
        </SidePanel>
      ) : null}
      {fullDialog ? (
        <Dialog full title="Sample full-width dialog" onClose={() => setFullDialog(false)} footer={<Button onClick={() => setFullDialog(false)}>Close</Button>}>
          <TextField label="Sample wide field" />
        </Dialog>
      ) : null}
    </>
  )
}
