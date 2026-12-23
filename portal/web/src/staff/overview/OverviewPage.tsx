import { useSearchParams } from 'react-router'
import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { Switch } from '../../shared/ui/Switch.view.tsx'
import { useNames } from '../users/users.queries.ts'
import { Overview } from './Overview.view.tsx'
import { dayOptions, overview, usersIn, viewIn } from './overview.model.ts'
import { useTotals } from './overview.queries.ts'

export function OverviewPage() {
  const [address] = useSearchParams()
  const view = viewIn(address)
  const totals = useTotals(view)
  const names = useNames(usersIn(totals.data)).data ?? new Map()
  return (
    <>
      <PageHead title="Overview" />
      <Switch label="Time" options={dayOptions(view)} />
      <Ready query={totals}>{(found) => <Overview {...overview(found, view, names)} />}</Ready>
    </>
  )
}
