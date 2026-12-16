import { Banner, Card } from '../../components/ui/Card'
import { EmptyState } from '../../components/ui/States'
import { useAuth } from '../../lib/authContext'

// Placeholder home. Each role's own home screen (prototype: Today, My patients, Procedure queue,
// Prescriptions, Dashboard) replaces this as its feature is built (TR-FE-01).
export function HomePage() {
  const { user, branch } = useAuth()
  const first = user?.full_name.split(/\s+/)[0] ?? ''
  return (
    <>
      <Banner
        title={`Welcome, ${first}`}
        description={branch ? `${branch.name} · ${branch.code}` : 'No branch is assigned to you yet.'}
      />
      <Card>
        <EmptyState title="Nothing here yet" icon="home">
          Your screens appear in the menu as each part of the platform is built.
        </EmptyState>
      </Card>
    </>
  )
}
