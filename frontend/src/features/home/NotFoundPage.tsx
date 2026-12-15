import { Link } from 'react-router'
import { Card } from '../../components/ui/Card'
import { EmptyState } from '../../components/ui/States'

export function NotFoundPage() {
  return (
    <Card>
      <EmptyState title="This page does not exist" icon="shield" action={<Link to="/">Go to your home</Link>}>
        Or you may not have access to it.
      </EmptyState>
    </Card>
  )
}
