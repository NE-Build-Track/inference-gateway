import { useSearchParams } from 'react-router'
import { readTotals } from '../../api/generated/staff.ts'
import { Totals } from '../../shared/totals/Totals.view.tsx'
import { dayOptions, viewIn } from '../../shared/totals/totals.model.ts'
import { useTotals } from '../../shared/totals/totals.queries.ts'
import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { Switch } from '../../shared/ui/Switch.view.tsx'
import { AllowanceNotice } from '../network/AllowanceNotice.view.tsx'
import { noticeOf } from '../network/network.model.ts'
import { useAllowance } from '../network/network.queries.ts'
import { useNames } from '../users/users.queries.ts'
import { overview, usersIn, WAYS } from './overview.model.ts'

export function OverviewPage() {
  const [address] = useSearchParams()
  const view = viewIn(address, WAYS)
  const totals = useTotals(view, readTotals)
  const notice = noticeOf(useAllowance())
  const names = useNames(usersIn(totals.data)).data ?? new Map()
  return (
    <>
      <PageHead title="Overview" />
      {notice && <AllowanceNotice message={notice} />}
      <Switch label="Time" options={dayOptions(view)} />
      <Ready query={totals}>{(found) => <Totals {...overview(found, view, names)} />}</Ready>
    </>
  )
}
