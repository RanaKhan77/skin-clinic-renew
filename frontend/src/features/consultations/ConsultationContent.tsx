import { Detail, DetailList } from '../../components/ui/Detail'
import { Hint } from '../../components/ui/Misc'
import { formatDate } from '../../lib/format'
import { actedText, followUpText, NOTE_FIELDS, numberText, type Content, type NoteOut } from './consultationsApi'

// A consultation as it is read: one version, or the live content of a submitted one (PRD #78 req. 10, 15). It shows what
// the server sent and never changes it; the journey of an item is named when the consultation covers more than one.

export function ConsultationContent({ content, notes }: { content: Content; notes: Partial<Record<string, NoteOut>> }) {
  const labels = new Map(content.journeys.map((j) => [j.journey_id, j.label ?? 'Journey']))
  const many = content.journeys.length > 1
  const forJourney = (id: number | null) => (many && id !== null && labels.has(id) ? ` · for ${labels.get(id)}` : '')
  const lines = content.prescription?.lines ?? []
  return (
    <div className="flex flex-col gap-4">
      <DetailList>
        {NOTE_FIELDS.map(({ field, label }) => (
          <Detail key={field} label={label} wide>
            {notes[field] ? (
              <>
                {notes[field].text}
                <Hint>{`Version ${notes[field].number}${notes[field].reviewed ? ' · Reviewed' : ''}`}</Hint>
              </>
            ) : null}
          </Detail>
        ))}
      </DetailList>
      <DetailList>
        {content.vitals.map((v) => (
          <Detail key={v.id} label={`${v.label ?? 'Clinical field'}${v.unit ? ` (${v.unit})` : ''}`}>
            {v.value_number !== null ? numberText(v.value_number) : v.value_text}
          </Detail>
        ))}
        {content.vitals.length === 0 ? <Detail label="Vitals" wide /> : null}
      </DetailList>
      <DetailList>
        <Detail label="Diagnosis" wide>
          {content.diagnoses.length === 0 ? null : (
            <ul className="m-0 list-none p-0">
              {content.diagnoses.map((d) => (
                <li key={d.id}>{`${[d.keyword, d.text].filter(Boolean).join(' · ')}${forJourney(d.journey_id)}`}</li>
              ))}
            </ul>
          )}
        </Detail>
        <Detail label="Recommended procedures" wide>
          {content.procedures.length === 0 ? null : (
            <ul className="m-0 list-none p-0">
              {content.procedures.map((p) => (
                <li key={p.id}>
                  {[
                    p.procedure,
                    p.instructions,
                    p.planned_sessions ? `${p.planned_sessions} ${p.planned_sessions === 1 ? 'session' : 'sessions'}` : null,
                    p.planned_on ? `planned ${formatDate(p.planned_on)}${p.planned_time ? ` ${p.planned_time.slice(0, 5)}` : ''}` : null,
                    actedText(p.acted_on_kind),
                  ]
                    .filter(Boolean)
                    .join(' · ') + forJourney(p.journey_id)}
                </li>
              ))}
            </ul>
          )}
        </Detail>
        <Detail label="Prescription" wide>
          {lines.length === 0 && !content.prescription?.text ? null : (
            <>
              {lines.length > 0 ? (
                <ul className="m-0 list-none p-0">
                  {lines.map((l) => (
                    <li key={l.id}>
                      {[l.medicine, l.unit, l.dosage, l.days ? `${l.days} days` : null, l.remarks, actedText(l.acted_on_kind)].filter(Boolean).join(' · ') + forJourney(l.journey_id)}
                    </li>
                  ))}
                </ul>
              ) : null}
              {content.prescription?.text}
            </>
          )}
        </Detail>
        <Detail label="Investigations" wide>
          {content.investigations.length === 0 ? null : (
            <ul className="m-0 list-none p-0">
              {content.investigations.map((i) => (
                <li key={i.id}>{`${[i.investigation, i.remarks].filter(Boolean).join(' · ')}${forJourney(i.journey_id)}`}</li>
              ))}
            </ul>
          )}
        </Detail>
        <Detail label="Follow-up">
          {content.follow_up ? followUpText(content.follow_up, formatDate) + forJourney(content.follow_up.journey_id) : null}
        </Detail>
        <Detail label="Allergies">{content.allergies}</Detail>
        <Detail label="Note for the desk (billing)" wide>
          {content.billing_comment}
        </Detail>
      </DetailList>
    </div>
  )
}
