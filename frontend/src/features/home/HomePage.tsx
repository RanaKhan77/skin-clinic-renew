import { Card } from '../../components/ui/Card'
import { EmptyState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'

// Placeholder home. Each role's own home screen (prototype: Today, My patients, Procedure queue,
// Prescriptions, Dashboard) replaces this as its feature is built (TR-FE-01).
export function HomePage() {
  const { user, branch } = useAuth()
  const first = user?.full_name.split(/\s+/)[0] ?? ''
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-card bg-accent-soft px-[22px] py-5">
        <div>
          <h1 className="text-accent-dark">Welcome, {first}</h1>
          <p className="mt-1 mb-0 text-muted">{branch ? `${branch.name} · ${branch.code}` : 'No branch is assigned to you yet.'}</p>
        </div>
      </div>
      <Card>
        <EmptyState title="Nothing here yet" icon="home">
          Your screens appear in the menu as each part of the platform is built.
        </EmptyState>
      </Card>
    </>
  )
}
