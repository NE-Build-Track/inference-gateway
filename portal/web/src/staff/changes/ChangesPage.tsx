import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { useNames } from '../users/users.queries.ts'
import { ChangeTable } from './ChangeTable.view.tsx'
import { changeRow, usersIn } from './changes.model.ts'
import { useChanges } from './changes.queries.ts'

export function ChangesPage() {
  const changes = useChanges()
  const names = useNames(usersIn(changes.data ?? [])).data ?? new Map()
  return (
    <>
      <PageHead title="Change log" />
      <Ready query={changes}>
        {(found) => (
          <ChangeTable
            changes={found.map((change) => changeRow(change, names))}
            more={changes.hasNextPage}
            busy={changes.isFetchingNextPage}
            onMore={() => changes.fetchNextPage()}
          />
        )}
      </Ready>
    </>
  )
}
