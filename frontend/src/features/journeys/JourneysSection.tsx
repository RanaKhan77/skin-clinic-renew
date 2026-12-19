import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Note } from '../../components/ui/Misc'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'
import { JourneyListCard } from './JourneyCards'
import { JourneyFormDialog } from './JourneyFormDialog'
import { PERMISSION, useJourneyOptions, usePatientJourneys } from './journeysApi'

/** Treatment journeys in the Reception patient panel (PRD #62 req. 6, 13; AC-TRT-01): one card per journey the user may
 *  see, and Start journey for a user who may start one. Shown with journeys.view. */
export function JourneysSection({ patientId, patientClosed }: { patientId: number; patientClosed: boolean }) {
  const { can } = useAuth()
  const journeys = usePatientJourneys(patientId)
  const options = useJourneyOptions()
  const [starting, setStarting] = useState(false)
  const enabled = options.data?.enabled === true
  const canStart = can(PERMISSION.create) && enabled && !patientClosed
  return (
    <section aria-label="Journeys" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3>Treatment journeys</h3>
        {canStart ? (
          <Button size="sm" variant="primary" onClick={() => setStarting(true)}>
            Start journey
          </Button>
        ) : null}
      </div>
      {options.data && !enabled ? <Note tone="info">Treatment journeys are switched off at this branch. Journeys can be read but not changed.</Note> : null}
      {journeys.isPending ? (
        <LoadingState label="Loading the journeys…" />
      ) : journeys.isError ? (
        <ErrorState title="The journeys could not be loaded" message={journeys.error.message} onRetry={() => void journeys.refetch()} />
      ) : journeys.data.items.length === 0 ? (
        <EmptyState title="No treatment journeys yet" icon="list">
          A doctor starts a journey for each course of treatment.
        </EmptyState>
      ) : (
        <div className="grid gap-2.5 md:grid-cols-2">
          {journeys.data.items.map((j) => (
            <JourneyListCard key={j.id} journey={j} />
          ))}
        </div>
      )}
      {starting && options.data ? (
        <JourneyFormDialog target={{ kind: 'start', patientId }} options={options.data} onClose={() => setStarting(false)} onDone={() => setStarting(false)} />
      ) : null}
    </section>
  )
}
