import { useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardHead } from '../../components/ui/Card'
import { Detail, DetailList } from '../../components/ui/Detail'
import { Badge, PageHeader } from '../../components/ui/Misc'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { VersionList } from '../../components/ui/VersionList'
import { useAuth } from '../../lib/authContext'
import { formatDateTime } from '../../lib/format'
import {
  changedText, errorText, KIND_LABEL, namedText, PERMISSION, useAssessment, useAssessmentVersion,
  type Named, type TemplateQuestion, type TemplateVersion, type VersionOut,
} from './assessmentsApi'

/** The assessment view (PRD #70 req. 6, 7; AC-ASM-03, BR-ASM-009, BR-ASM-010): the answers of one version against the
 *  assessment's own template version, deactivated questions and options marked, and the version history newest first
 *  with who, when and what each version changed. Update (assessments.update) opens the form for the next version. */
export function AssessmentViewPage() {
  const id = Number(useParams().assessmentId)
  const navigate = useNavigate()
  const { can } = useAuth()
  const detail = useAssessment(id)
  const [chosen, setChosen] = useState<number | null>(null)
  if (detail.isPending) return <LoadingState label="Loading the assessment…" />
  if (detail.isError) return <ErrorState message={errorText(detail.error)} onRetry={() => void detail.refetch()} />
  const d = detail.data
  const a = d.assessment
  const selected = chosen ?? d.latest.number
  const person = a.patient
  const description = [person?.patient_number, a.visit_number ? `Visit ${a.visit_number}` : null].filter(Boolean).join(' · ')
  return (
    <div className="flex flex-col gap-[18px]">
      <PageHeader
        title={person ? `Assessment · ${person.full_name}` : 'Assessment'}
        description={description || undefined}
        actions={
          can(PERMISSION.update) ? (
            <Button variant="primary" onClick={() => navigate(`/reception/patients/${a.patient_id}/assessment?update=${a.id}`)}>
              Update
            </Button>
          ) : null
        }
      />
      <div className="grid items-start gap-[18px] lg:grid-cols-[minmax(0,1fr)_340px]">
        {selected === d.latest.number ? (
          <Answers version={d.latest} template={d.template} />
        ) : (
          <SelectedVersion id={a.id} number={selected} template={d.template} />
        )}
        <Card aria-label="Version history">
          <CardHead title="Versions" />
          <CardBody>
            <VersionList
              label="Versions"
              selected={selected}
              onSelect={(key) => setChosen(Number(key))}
              items={d.versions.map((v) => ({
                key: v.number,
                title: `Version ${v.number}`,
                badge: KIND_LABEL[v.kind],
                sub: (
                  <>
                    <span className="block">{`by ${v.filled_by_name ?? 'unknown'} · ${formatDateTime(v.filled_at)}`}</span>
                    {v.number > 1 && changedText(v.changed, d.template.questions) ? (
                      <span className="block">{`Changed: ${changedText(v.changed, d.template.questions)}`}</span>
                    ) : null}
                  </>
                ),
              }))}
            />
          </CardBody>
        </Card>
      </div>
    </div>
  )
}

function SelectedVersion({ id, number, template }: { id: number; number: number; template: TemplateVersion }) {
  const version = useAssessmentVersion(id, number, true)
  if (version.isPending) {
    return (
      <Card aria-label="Answers">
        <LoadingState label="Loading the version…" />
      </Card>
    )
  }
  if (version.isError) {
    return (
      <Card aria-label="Answers">
        <ErrorState message={errorText(version.error)} onRetry={() => void version.refetch()} />
      </Card>
    )
  }
  return <Answers version={version.data.version} template={template} />
}

const list = (values: Named[]) => (values.length === 0 ? null : values.map(namedText).join(', '))

/** What one version holds, by the questions of the template version the assessment was filled against. */
function Answers({ version, template }: { version: VersionOut; template: TemplateVersion }) {
  const byQuestion = new Map(version.answers.map((a) => [a.question_id, a]))
  // A deactivated question shows when it was answered; an active one always shows, answered or not.
  const questions = template.questions.filter((q) => q.is_active || byQuestion.has(q.id))
  return (
    <Card aria-label="Answers">
      <CardHead title={`Version ${version.number}`} actions={<Badge tone="teal">{KIND_LABEL[version.kind]}</Badge>} />
      <CardBody className="flex flex-col gap-4">
        <DetailList>
          <Detail label="Main reason">{version.primary_concern ? namedText(version.primary_concern) : null}</Detail>
          <Detail label="Other concerns">{list(version.secondary_concerns)}</Detail>
          <Detail label="Treatments of interest">{list(version.treatment_interests)}</Detail>
          <Detail label="Areas of concern">{list(version.areas)}</Detail>
          <Detail label="Reception observations" wide>
            {version.observations}
          </Detail>
        </DetailList>
        <h3>{`Checklist version ${template.number}`}</h3>
        <DetailList>
          {questions.map((q) => (
            <Detail key={q.id} label={q.is_active ? q.text : `${q.text} (inactive)`} wide>
              {answerText(q, byQuestion.get(q.id))}
            </Detail>
          ))}
        </DetailList>
      </CardBody>
    </Card>
  )
}

function answerText(q: TemplateQuestion, a: VersionOut['answers'][number] | undefined): string | null {
  if (!a) return null
  if (q.kind === 'free_text') return a.text_value
  if (q.kind === 'yes_no') return a.yes_no === null ? null : a.yes_no ? 'Yes' : 'No'
  const chosen = q.options.filter((o) => a.option_ids.includes(o.id)).map((o) => (o.is_active ? o.label : `${o.label} (inactive)`))
  return chosen.length === 0 ? null : chosen.join(', ')
}
