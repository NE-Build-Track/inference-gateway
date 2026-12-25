import { useNavigate, useSearchParams } from 'react-router'
import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { modelsIn } from '../prices/prices.model.ts'
import { usePrices } from '../prices/prices.queries.ts'
import { useNames } from '../users/users.queries.ts'
import { FindRequests } from './FindRequests.view.tsx'
import { RequestTable } from './RequestTable.view.tsx'
import { addressOf, filterIn, type Names, requestRow, usersIn } from './requests.model.ts'
import { useRequests } from './requests.queries.ts'

const NOBODY: Names = new Map()

export function RequestsPage() {
  const [address, setAddress] = useSearchParams()
  const navigate = useNavigate()
  const filter = filterIn(address)
  const requests = useRequests(filter)
  const prices = usePrices()
  const users = filter.user ? [filter.user] : usersIn(requests.data ?? [])
  const names = useNames(users).data ?? NOBODY
  return (
    <>
      <PageHead title="Requests" />
      <FindRequests
        filter={filter}
        models={modelsIn(prices.data ?? [])}
        user={filter.user ? (names.get(filter.user) ?? filter.user) : null}
        onFilter={(wanted) => setAddress(addressOf(wanted))}
        onOpen={(request) => navigate(`/requests/${encodeURIComponent(request)}`)}
      />
      <Ready query={requests}>
        {(found) => (
          <RequestTable
            requests={found.map((request) => requestRow(request, names))}
            more={requests.hasNextPage}
            busy={requests.isFetchingNextPage}
            onMore={() => requests.fetchNextPage()}
          />
        )}
      </Ready>
    </>
  )
}
