import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Card, CardBody, CardFoot } from '../../components/ui/Card'
import { Hint, Note } from '../../components/ui/Misc'
import { NoteField } from '../../components/ui/NoteField'
import { Select } from '../../components/ui/Select'
import { api, ApiError } from '../../lib/api'
import { JourneyFormDialog } from '../journeys/JourneyFormDialog'
import { useJourneyOptions } from '../journeys/journeysApi'
import { useRequestId } from '../reception/idempotency'
import {
  errorText, keys, NOTE_FIELDS, type ConsultationDetail, type Medicine, type NoteName, type NoteOut, type Options,
} from './consultationsApi'
import { draftFrom, newKey, placeOf, saveBody, vitalFields, type Draft, type Sent } from './draft'
import { DiagnosisPart, FollowUpPart, InvestigationsPart, Part, PrescriptionPart, ProceduresPart, VitalsPart, type JourneyInfo } from './EditorSections'
import { NoteVersionsDialog } from './NoteVersionsDialog'

// The consultation form of a draft or reopened consultation (PRD #78 req. 4 to 11, 14, 15). The draft lives in the browser
// and is sent whole by Save draft, or by Submit (which saves first, then submits the version that save made). Notes are saved
// field by field and only by an explicit Save note, so an unconfirmed draft never replaces a saved value (AC-VOI-01). The
// server checks every rule; its refusal is shown on the item or part it names.

type Errors = { rows: Record<string, string>; parts: Record<string, string>; general: string | null; stale: boolean }
const NO_ERRORS: Errors = { rows: {}, parts: {}, general: null, stale: false }
type Saved = { number: number; text: string; reviewed: boolean }
/** A save or submit that failed, with where each row it sent sat in the request. */
type Failure = { err: unknown; sent: Sent | null }

export function ConsultationEditor({
  detail, options, onReload,
}: {
  detail: ConsultationDetail
  options: Options
  /** Reads the consultation again and rebuilds the form from it. */
  onReload: () => void
}) {
  const c = detail.consultation
  const client = useQueryClient()
  const saveRequest = useRequestId()
  const journeyRequest = useRequestId()
  const keywordRequest = useRequestId()
  const submitRequest = useRequestId()
  const [version, setVersion] = useState(c.version)
  const [draft, setDraft] = useState<Draft>(() => draftFrom(detail.content))
  const [errors, setErrors] = useState<Errors>(NO_ERRORS)
  const [flash, setFlash] = useState<string | null>(null)
  const [keywords, setKeywords] = useState<Options['diagnosis_keywords']>([])
  const [keywordError, setKeywordError] = useState<string | undefined>()
  const [starting, setStarting] = useState(false)
  const [linkChoice, setLinkChoice] = useState('')
  const journeyOptions = useJourneyOptions(starting)

  const journeys: JourneyInfo = { on: c.journeys_enabled, links: detail.content.journeys }
  const links = journeys.links.map((j) => j.journey_id)
  const fields = vitalFields(options, detail.content)
  const allKeywords = [...options.diagnosis_keywords, ...keywords.filter((k) => !options.diagnosis_keywords.some((o) => o.id === k.id))]
  const patch = (part: Partial<Draft>) => setDraft((d) => ({ ...d, ...part }))
  const reload = () => void client.invalidateQueries({ queryKey: keys.detail(c.id) })

  // --- Notes: a draft per field in the browser; what is saved is the server's, with what this screen just saved on top.
  const [noteDrafts, setNoteDrafts] = useState<Record<NoteName, string>>(() => ({
    complaints: detail.notes.complaints?.text ?? '', findings: detail.notes.findings?.text ?? '', treatment_advised: detail.notes.treatment_advised?.text ?? '',
  }))
  const [local, setLocal] = useState<Partial<Record<NoteName, Saved>>>({})
  const [noteErrors, setNoteErrors] = useState<Partial<Record<NoteName, string>>>({})
  const [noteBusy, setNoteBusy] = useState<NoteName | null>(null)
  const [versionsOf, setVersionsOf] = useState<NoteName | null>(null)
  const noteRequest = useRequestId()
  const savedOf = (field: NoteName): Saved | null => {
    const server: NoteOut | undefined = detail.notes[field]
    const mine = local[field]
    if (mine && mine.number > (server?.number ?? 0)) return mine
    if (mine && server && mine.number === server.number) return { ...server, reviewed: server.reviewed || mine.reviewed }
    return server ? { number: server.number, text: server.text, reviewed: server.reviewed } : null
  }
  const dirtyNotes = NOTE_FIELDS.filter(({ field }) => noteDrafts[field] !== (savedOf(field)?.text ?? ''))

  const saveNote = useMutation({
    mutationFn: ({ field }: { field: NoteName }) => {
      const body = { text: noteDrafts[field], based_on: savedOf(field)?.number ?? 0, reviewed: false }
      return api<{ field: NoteName; number: number }>(`/consultations/${c.id}/notes/${field}`, { json: body, idempotencyKey: noteRequest.idFor({ field, body }) })
    },
    onMutate: ({ field }) => {
      setNoteBusy(field)
      setNoteErrors((e) => ({ ...e, [field]: undefined }))
    },
    onSuccess: (result, { field }) => {
      noteRequest.forget()
      setLocal((l) => ({ ...l, [field]: { number: result.number, text: noteDrafts[field], reviewed: false } }))
      reload()
    },
    onError: (err, { field }) => setNoteErrors((e) => ({ ...e, [field]: errorText(err) })),
    onSettled: () => setNoteBusy(null),
  })
  const reviewNote = useMutation({
    mutationFn: ({ field }: { field: NoteName }) => {
      const body = { number: savedOf(field)?.number ?? 0 }
      return api<{ field: NoteName; number: number }>(`/consultations/${c.id}/notes/${field}/review`, { json: body, idempotencyKey: noteRequest.idFor({ field, review: body }) })
    },
    onMutate: ({ field }) => {
      setNoteBusy(field)
      setNoteErrors((e) => ({ ...e, [field]: undefined }))
    },
    onSuccess: (result, { field }) => {
      noteRequest.forget()
      setLocal((l) => ({ ...l, [field]: { number: result.number, text: savedOf(field)?.text ?? noteDrafts[field], reviewed: true } }))
      reload()
    },
    onError: (err, { field }) => setNoteErrors((e) => ({ ...e, [field]: errorText(err) })),
    onSettled: () => setNoteBusy(null),
  })

  // --- Refusals, shown where the server says they belong.
  function refuse(err: unknown, sent: Sent | null) {
    if (!(err instanceof ApiError)) return setErrors({ ...NO_ERRORS, general: String(err) })
    const stale = err.code === 'stale_record'
    const actedId = err.code === 'item_acted_on' && typeof err.details?.item === 'number' ? `i${err.details.item}` : null
    const place = actedId ? { row: actedId } : placeOf(err.field, sent)
    if (place && 'row' in place) return setErrors({ ...NO_ERRORS, rows: { [place.row]: err.message } })
    if (place && 'part' in place) return setErrors({ ...NO_ERRORS, parts: { [place.part]: err.message } })
    setErrors({ ...NO_ERRORS, general: err.message, stale })
  }
  const body = () => saveBody(draft, { version, journeysOn: journeys.on, links, fields })
  const putDraft = (built: ReturnType<typeof body>) =>
    api<{ id: number; version: number }>(`/consultations/${c.id}`, { method: 'PUT', json: built.body, idempotencyKey: saveRequest.idFor(built.body) })

  const save = useMutation<{ version: number; fresh: ConsultationDetail | null }, Failure>({
    mutationFn: async () => {
      const built = body()
      const result = await putDraft(built).catch((err: unknown) => Promise.reject({ err, sent: built.sent }))
      saveRequest.forget()
      // Rebuild from what the server holds when it reflects this save, so new rows get their ids (a second save changes them in place).
      const fresh = await client.fetchQuery({ queryKey: keys.detail(c.id), queryFn: () => api<ConsultationDetail>(`/consultations/${c.id}`), staleTime: 0 }).catch(() => null)
      return { version: result.version, fresh: fresh && fresh.consultation.version === result.version ? fresh : null }
    },
    onMutate: () => {
      setErrors(NO_ERRORS)
      setFlash(null)
    },
    onSuccess: ({ version: next, fresh }) => {
      setVersion(next)
      if (fresh) setDraft(draftFrom(fresh.content))
      setFlash('Draft saved.')
      reload()
    },
    onError: (failure) => refuse(failure.err, failure.sent),
  })

  const submit = useMutation<{ id: number; number: number }, Failure>({
    mutationFn: async () => {
      const built = body()
      const saved = await putDraft(built).catch((err: unknown) => Promise.reject({ err, sent: built.sent }))
      saveRequest.forget()
      setVersion(saved.version)
      const submitBody = { version: saved.version }
      return api<{ id: number; number: number }>(`/consultations/${c.id}/submit`, { json: submitBody, idempotencyKey: submitRequest.idFor(submitBody) }).catch((err: unknown) => Promise.reject({ err, sent: null }))
    },
    onMutate: () => {
      setErrors(NO_ERRORS)
      setFlash(null)
    },
    onSuccess: async () => {
      submitRequest.forget()
      await client.invalidateQueries({ queryKey: keys.all })
    },
    onError: (failure) => refuse(failure.err, failure.sent),
  })

  function trySubmit() {
    if (dirtyNotes.length > 0) {
      setErrors({ ...NO_ERRORS, general: `Save or discard the change to ${dirtyNotes.map((n) => n.label).join(', ')} before submitting.` })
      return
    }
    submit.mutate()
  }

  // --- Journeys: link, unlink and start carry the consultation's version and bring back its next one.
  const journeyChange = useMutation({
    mutationFn: ({ path, json }: { path: string; json: Record<string, unknown> }) => {
      const body = { ...json, version }
      return api<{ consultation: { version: number } }>(path, { json: body, idempotencyKey: journeyRequest.idFor({ path, body }) })
    },
    onMutate: () => setErrors(NO_ERRORS),
    onSuccess: (result) => {
      journeyRequest.forget()
      setVersion(result.consultation.version)
      setLinkChoice('')
      reload()
    },
    onError: (err) => refuse(err, null),
  })

  const addKeyword = (name: string): Promise<string | null> => {
    setKeywordError(undefined)
    return api<{ keyword: { id: number; name: string } }>('/consultations/diagnosis-keywords', { json: { name }, idempotencyKey: keywordRequest.idFor({ name }) })
      .then(({ keyword }) => {
        keywordRequest.forget()
        setKeywords((k) => [...k, keyword])
        void client.invalidateQueries({ queryKey: ['consultations', 'options'] })
        setDraft((d) =>
          d.diagnoses.some((r) => r.keywordId === keyword.id)
            ? d
            : { ...d, diagnoses: [...d.diagnoses, { key: newKey(), id: null, journey: links.length === 1 && journeys.on ? String(links[0]) : '', keywordId: keyword.id, name: keyword.name, text: '' }] },
        )
        return null
      })
      .catch((err: unknown) => {
        const message = errorText(err)
        setKeywordError(message)
        return message
      })
  }
  const searchMedicines = (q: string): Promise<Medicine[] | string> =>
    api<{ medicines: Medicine[] }>('/consultations/medicines/search', { json: { q } }).then((r) => r.medicines, (err: unknown) => errorText(err))

  const busy = save.isPending || submit.isPending
  const rowErrors = errors.rows
  const linkable = c.linkable_journeys
  return (
    <Card aria-label="Consultation form">
      <CardBody className="flex flex-col gap-[22px]">
        {c.status === 'reopened' ? <Note tone="info">This consultation was reopened. Saving and submitting it makes the next version; the earlier versions stay readable.</Note> : null}
        {journeys.on ? (
          <Part title="Journeys" error={errors.parts.journeys}>
            {journeys.links.length === 0 ? <Hint>No treatment journey is linked yet. Add or start one to record items under it.</Hint> : null}
            <ul aria-label="Linked journeys" className="m-0 flex list-none flex-wrap gap-2 p-0">
              {journeys.links.map((j) => (
                <li key={j.journey_id} className="flex items-center gap-1.5">
                  <b>{j.label}</b>
                  {j.doctor ? <Hint>{j.doctor}</Hint> : null}
                  <Button size="sm" variant="ghost" aria-label={`Unlink ${j.label}`} onClick={() => journeyChange.mutate({ path: `/consultations/${c.id}/journeys/${j.journey_id}/unlink`, json: {} })}>
                    Unlink
                  </Button>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap items-end gap-3">
              {linkable.length > 0 ? (
                <>
                  <Select
                    label="Add an Active journey"
                    value={linkChoice}
                    onChange={(e) => setLinkChoice(e.target.value)}
                    options={[{ value: '', label: 'Choose the journey' }, ...linkable.map((j) => ({ value: String(j.id), label: `${j.label ?? 'Journey'}${j.doctor ? ` · ${j.doctor}` : ''}` }))]}
                  />
                  <Button busy={journeyChange.isPending} onClick={() => linkChoice !== '' && journeyChange.mutate({ path: `/consultations/${c.id}/journeys`, json: { journey_id: Number(linkChoice) } })}>
                    Add journey
                  </Button>
                </>
              ) : null}
              {c.can.start_journey ? (
                <Button onClick={() => setStarting(true)}>Start journey</Button>
              ) : null}
            </div>
          </Part>
        ) : null}
        {NOTE_FIELDS.filter(({ field }) => field !== 'treatment_advised').map(({ field, label }) => noteField(field, label))}
        <VitalsPart fields={fields} values={draft.vitals} errors={errors.parts} onChange={(id, value) => patch({ vitals: { ...draft.vitals, [id]: value } })} />
        <DiagnosisPart
          rows={draft.diagnoses}
          keywords={allKeywords}
          journeys={journeys}
          rowErrors={rowErrors}
          keywordError={keywordError}
          onChange={(diagnoses) => patch({ diagnoses })}
          onAddKeyword={addKeyword}
          onAddText={(text) => patch({ diagnoses: [...draft.diagnoses, { key: newKey(), id: null, journey: links.length === 1 && journeys.on ? String(links[0]) : '', keywordId: null, name: '', text }] })}
        />
        <ProceduresPart rows={draft.procedures} procedures={options.procedures} journeys={journeys} rowErrors={rowErrors} onChange={(procedures) => patch({ procedures })} />
        <PrescriptionPart
          rows={draft.lines}
          text={draft.prescriptionText}
          units={options.units}
          journeys={journeys}
          rowErrors={rowErrors}
          error={errors.parts['prescription.text']}
          search={searchMedicines}
          onChange={(lines) => patch({ lines })}
          onText={(prescriptionText) => patch({ prescriptionText })}
        />
        <InvestigationsPart rows={draft.investigations} investigations={options.investigations} journeys={journeys} rowErrors={rowErrors} onChange={(investigations) => patch({ investigations })} />
        {noteField('treatment_advised', 'Treatment advised')}
        <FollowUpPart
          value={draft.followUp}
          journeys={journeys}
          allergies={draft.allergies}
          billing={draft.billing}
          errors={{ follow_up: errors.parts.follow_up ?? '', allergies: errors.parts.allergies ?? '', billing_comment: errors.parts.billing_comment ?? '' }}
          onChange={(followUp) => patch({ followUp })}
          onAllergies={(allergies) => patch({ allergies })}
          onBilling={(billing) => patch({ billing })}
        />
      </CardBody>
      <CardFoot>
        <div className="mr-auto flex min-w-0 flex-col gap-2">
          {flash ? <Note tone="ok">{flash}</Note> : null}
          {errors.general ? (
            <Note tone="error">
              {errors.general}
              {errors.stale ? (
                <div className="mt-2">
                  <Button size="sm" onClick={onReload}>
                    Reload the consultation
                  </Button>
                </div>
              ) : null}
            </Note>
          ) : null}
        </div>
        <Button busy={save.isPending} disabled={busy} onClick={() => save.mutate()}>
          Save draft
        </Button>
        <Button variant="primary" size="big" busy={submit.isPending} disabled={busy} onClick={trySubmit}>
          Submit consultation
        </Button>
      </CardFoot>
      {starting && journeyOptions.data ? (
        <JourneyFormDialog
          target={{ kind: 'consultation', consultationId: c.id, version }}
          options={journeyOptions.data}
          onClose={() => setStarting(false)}
          onDone={(result) => {
            setStarting(false)
            const next = (result as { consultation?: { version?: number } } | undefined)?.consultation?.version
            if (typeof next === 'number') setVersion(next)
            setFlash('Journey started and linked.')
            reload()
          }}
        />
      ) : null}
      {versionsOf ? <NoteVersionsDialog consultationId={c.id} field={versionsOf} onClose={() => setVersionsOf(null)} /> : null}
    </Card>
  )

  function noteField(field: NoteName, label: string) {
    const saved = savedOf(field)
    return (
      <NoteField
        key={field}
        label={label}
        value={noteDrafts[field]}
        onChange={(value) => setNoteDrafts((d) => ({ ...d, [field]: value }))}
        savedNumber={saved?.number ?? 0}
        reviewed={saved?.reviewed ?? false}
        dirty={noteDrafts[field] !== (saved?.text ?? '')}
        onSave={() => saveNote.mutate({ field })}
        onDiscard={() => setNoteDrafts((d) => ({ ...d, [field]: saved?.text ?? '' }))}
        onReview={() => reviewNote.mutate({ field })}
        versionCount={Math.max(0, (saved?.number ?? 0) - 1)}
        onShowVersions={() => setVersionsOf(field)}
        busy={noteBusy === field}
        error={noteErrors[field]}
      />
    )
  }
}
