import { useSearchParams } from 'react-router'
import { customerRequests, customerTotals } from '../../api/generated/customer.ts'
import { useRequestList } from '../../shared/requests/requests.queries.ts'
import { startOf } from '../../shared/time/time.model.ts'
import { Totals } from '../../shared/totals/Totals.view.tsx'
import { dayOptions, viewIn } from '../../shared/totals/totals.model.ts'
import { useTotals } from '../../shared/totals/totals.queries.ts'
import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { Switch } from '../../shared/ui/Switch.view.tsx'
import { RequestTable } from './RequestTable.view.tsx'
import { requestRow, usage, WAYS } from './usage.model.ts'

export function UsagePage() {
  const [address] = useSearchParams()
  const view = viewIn(address, WAYS)
  const totals = useTotals(view, customerTotals)
  const requests = useRequestList({
    queryKey: ['requests', view.days],
    start: () => startOf(Number(view.days), Date.now() / 1000),
    read: customerRequests,
    staleTime: 0,
  })
  return (
    <>
      <PageHead title="Usage" />
      <Switch label="Time" options={dayOptions(view)} />
      <Ready query={totals}>{(found) => <Totals {...usage(found, view)} />}</Ready>
      <Ready query={requests}>
        {(found) => (
          <RequestTable
            requests={found.map(requestRow)}
            more={requests.hasNextPage}
            busy={requests.isFetchingNextPage}
            onMore={() => requests.fetchNextPage()}
          />
        )}
      </Ready>
    </>
  )
}
