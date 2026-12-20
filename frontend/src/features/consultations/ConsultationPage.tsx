import { useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Dialog } from '../../components/ui/Dialog'
import { Badge, Hint, PageHeader } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { VersionList } from '../../components/ui/VersionList'
import { formatDate, formatDateTime } from '../../lib/format'
import { usePatientDetails, type PatientDetails } from '../reception/receptionApi'
import { ConsultationContent } from './ConsultationContent'
import { ConsultationEditor } from './ConsultationEditor'
import {
  errorText, useConsultation, useConsultationOptions, useConsultationVersion, type ConsultationDetail, type Options, type VersionHead,
} from './consultationsApi'
import { Part } from './EditorSections'
import { ProfileAside } from './ProfileAside'
import { ReopenDialog } from './ReopenDialog'

// Doctor › Consultation (PRD #78 req. 2, 4 to 12, 15; prototype PAGES.consult): the profile beside the form. A draft or
// reopened consultation of the signed-in doctor is edited; a submitted one is read-only with Print case sheet, Reopen and
// the version history; any other reader sees the last submitted version. What a user may do comes from the server's
// ``can`` flags; the server refuses anyway.

export function ConsultationPage() {
  const id = Number(useParams().consultationId)
  const [reloads, setReloads] = useState(0)
  const detail = useConsultation(id)
  const options = useConsultationOptions()
  if (detail.isPending || options.isPending) return <LoadingState label="Loading the consultation…" />
  if (detail.isError) return <ErrorState message={errorText(detail.error)} onRetry={() => void detail.refetch()} />
  if (options.isError) return <ErrorState message={errorText(options.error)} onRetry={() => void options.refetch()} />
  return (
    <WithPatient
      key={`${id}:${reloads}`}
      detail={detail.data}
      options={options.data}
      onReload={() => void detail.refetch().then(() => setReloads((n) => n + 1))}
    />
  )
}

function WithPatient({ detail, options, onReload }: { detail: ConsultationDetail; options: Options; onReload: () => void }) {
  const patient = usePatientDetails(detail.consultation.patient_id)
  if (patient.isPending) return <LoadingState label="Loading the consultation…" />
  if (patient.isError) return <ErrorState message={errorText(patient.error)} onRetry={() => void patient.refetch()} />
  return <ConsultationView detail={detail} options={options} patient={patient.data} onReload={onReload} />
}

const statusText = (c: ConsultationDetail['consultation']) =>
  c.status === 'submitted' ? `Submitted · version ${c.submitted_version}` : c.status === 'reopened' ? 'Reopened' : 'Draft'

function ConsultationView({ detail, options, patient, onReload }: { detail: ConsultationDetail; options: Options; patient: PatientDetails; onReload: () => void }) {
  const navigate = useNavigate()
  const c = detail.consultation
  const editing = c.can.edit
  const latest = detail.versions[0]?.number ?? null
  const [chosen, setChosen] = useState<number | null>(null)
  const [reopening, setReopening] = useState(false)
  const selected = chosen ?? (detail.shown.source === 'version' ? detail.shown.number : latest)
  const printPath = `/doctor/consultations/${c.id}/print${selected !== null && selected !== latest ? `?version=${selected}` : ''}`
  return (
    <div className="flex flex-col gap-[18px]">
      <PageHeader
        title={`Consultation · ${patient.full_name}`}
        description={
          <span className="inline-flex flex-wrap items-center gap-2">
            {`${patient.patient_number} · ${formatDate(c.consulted_on)}${c.doctor ? ` · ${c.doctor}` : ''}`}
            <Badge tone={c.status === 'submitted' ? 'green' : c.status === 'reopened' ? 'amber' : 'blue'}>{statusText(c)}</Badge>
          </span>
        }
        actions={
          <>
            {c.can.print ? (
              <Button icon="file" onClick={() => void navigate(printPath)}>
                Print case sheet
              </Button>
            ) : null}
            {c.can.reopen ? (
              <Button variant="primary" onClick={() => setReopening(true)}>
                Reopen
              </Button>
            ) : null}
          </>
        }
      />
      <div className="grid items-start gap-[18px] xl:grid-cols-[360px_minmax(0,1fr)]">
        <div className="flex flex-col gap-3.5">
          <ProfileAside patient={patient} consultedOn={c.consulted_on} />
          {detail.versions.length > 0 ? <Versions versions={detail.versions} selected={selected} latest={latest} onSelect={setChosen} /> : null}
        </div>
        {editing ? (
          <ConsultationEditor detail={detail} options={options} onReload={onReload} />
        ) : (
          <ReadOnly detail={detail} selected={selected} latest={latest} />
        )}
      </div>
      {reopening ? (
        <ReopenDialog
          consultationId={c.id}
          version={c.version}
          onClose={() => setReopening(false)}
          onDone={() => {
            setReopening(false)
            setChosen(null)
          }}
        />
      ) : null}
      {editing && chosen !== null ? <VersionDialog consultationId={c.id} number={chosen} onClose={() => setChosen(null)} /> : null}
    </div>
  )
}

/** Who submitted a version and when, and for an amend why it was reopened. */
function Versions({ versions, selected, latest, onSelect }: { versions: VersionHead[]; selected: number | null; latest: number | null; onSelect: (n: number) => void }) {
  return (
    <Card aria-label="Version history">
      <CardHead title="Versions" />
      <CardBody>
        <VersionList
          label="Versions"
          selected={selected}
          onSelect={(key) => onSelect(Number(key))}
          items={versions.map((v) => ({
            key: v.number,
            title: `Version ${v.number}`,
            badge: v.number === latest ? 'Current' : undefined,
            sub: (
              <>
                <span className="block">{`by ${v.submitted_by_name ?? 'unknown'} · ${formatDateTime(v.submitted_at)}`}</span>
                {v.reopen_reason ? <span className="block">{`Reopened by ${v.reopened_by_name ?? 'unknown'}: ${v.reopen_reason}`}</span> : null}
              </>
            ),
          }))}
        />
      </CardBody>
    </Card>
  )
}

/** A submitted consultation, or the last submitted version of one, read-only; an earlier version is read from the server. */
function ReadOnly({ detail, selected, latest }: { detail: ConsultationDetail; selected: number | null; latest: number | null }) {
  const earlier = selected !== null && selected !== latest
  const version = useConsultationVersion(detail.consultation.id, selected ?? 0, earlier)
  const title = selected === null ? 'Consultation' : `Version ${selected}`
  return (
    <Card aria-label="Consultation">
      <CardHead title={title} />
      <CardBody className="flex flex-col gap-4">
        {earlier && version.isPending ? (
          <LoadingState label="Loading the version…" />
        ) : earlier && version.isError ? (
          <ErrorState message={errorText(version.error)} onRetry={() => void version.refetch()} />
        ) : (
          <Body content={earlier && version.data ? version.data.content : detail.content} notes={earlier && version.data ? version.data.notes : detail.notes} />
        )}
        {detail.consultation.status === 'reopened' ? <Hint>This consultation was reopened and is being changed. This is its last submitted version.</Hint> : null}
      </CardBody>
    </Card>
  )
}

function Body({ content, notes }: { content: ConsultationDetail['content']; notes: ConsultationDetail['notes'] }) {
  return (
    <>
      <Part title="Journeys">
        {content.journeys.length === 0 ? <Hint>No treatment journey.</Hint> : <p className="m-0">{content.journeys.map((j) => j.label).join(', ')}</p>}
      </Part>
      <ConsultationContent content={content} notes={notes} />
    </>
  )
}

/** An earlier version beside the form of a reopened consultation. */
function VersionDialog({ consultationId, number, onClose }: { consultationId: number; number: number; onClose: () => void }) {
  const version = useConsultationVersion(consultationId, number, true)
  return (
    <Dialog title={`Version ${number}`} wide onClose={onClose} footer={<Button onClick={onClose}>Close</Button>}>
      {version.isPending ? (
        <LoadingState label="Loading the version…" />
      ) : version.isError ? (
        <ErrorState message={errorText(version.error)} onRetry={() => void version.refetch()} />
      ) : (
        <Body content={version.data.content} notes={version.data.notes} />
      )}
    </Dialog>
  )
}
