import { useState } from 'react'
import { useParams } from 'react-router'
import type { RequestRecord } from '../../api/generated/staff.ts'
import { moneyProblem } from '../../shared/operation.ts'
import { Ready } from '../../shared/ui/Ready.tsx'
import { useNames } from '../users/users.queries.ts'
import { ConfirmCorrection } from './ConfirmCorrection.view.tsx'
import { CorrectionForm } from './CorrectionForm.view.tsx'
import { RequestView } from './RequestView.view.tsx'
import { correctionPlan, requestDetails, usersIn } from './requests.model.ts'
import { useCorrect, useLookUpCost, useRequest } from './requests.queries.ts'
import type { Correction } from './requests.types.ts'

const ASKED = 'It will be looked up within a few seconds. Load this page again to see it'

export function RequestPage() {
  const { id = '' } = useParams()
  const request = useRequest(id)
  const names = useNames(usersIn(request.data ? [request.data] : []))
  const lookUp = useLookUpCost(id)
  const [correcting, setCorrecting] = useState(false)
  return (
    <Ready query={request}>
      {(found) => (
        <>
          <RequestView
            request={requestDetails(found, names.data ?? new Map())}
            looking={lookUp.isPending}
            lookup={lookUp.isSuccess ? ASKED : (lookUp.error?.message ?? null)}
            onCorrect={() => setCorrecting(true)}
            onLookUp={() => lookUp.mutate()}
          />
          {correcting && <Correcting request={found} onClose={() => setCorrecting(false)} />}
        </>
      )}
    </Ready>
  )
}

const EMPTY: Correction = { way: 'back', amount: '', reason: '' }

/** First the correction, and then what it will change. */
function Correcting({ request, onClose }: { request: RequestRecord; onClose: () => void }) {
  const [draft, setDraft] = useState(EMPTY)
  const [ready, setReady] = useState(false)
  const correct = useCorrect(request.id)
  if (!ready) {
    return (
      <CorrectionForm
        draft={draft}
        currency={request.currency.toUpperCase()}
        onSubmit={(given) => {
          setDraft(given)
          setReady(true)
        }}
        onClose={onClose}
      />
    )
  }
  return (
    <ConfirmCorrection
      plan={correctionPlan(request, draft)}
      busy={correct.isPending}
      problem={moneyProblem(correct.error)}
      onConfirm={() => correct.mutate(draft, { onSuccess: onClose })}
      onBack={() => setReady(false)}
      onClose={onClose}
    />
  )
}
