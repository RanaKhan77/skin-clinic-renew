import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardFoot, CardHead } from '../../components/ui/Card'
import { Badge, Note, PageHeader } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'

// Development only: every shared component in one place, to check the look against the approved
// prototype at desktop, tablet and mobile widths before screens use it. Invented text only.
export function GalleryPage() {
  const [busy, setBusy] = useState(false)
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
    </>
  )
}
