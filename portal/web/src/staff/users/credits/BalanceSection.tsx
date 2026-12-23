import { useState } from 'react'
import type { User } from '../../../api/generated/staff.ts'
import { moneyProblem } from '../../../shared/operation.ts'
import { Ready } from '../../../shared/ui/Ready.tsx'
import { Section } from '../../../shared/ui/Section.view.tsx'
import { Balance } from './Balance.view.tsx'
import { ConfirmCredit } from './ConfirmCredit.view.tsx'
import { CreditForm } from './CreditForm.view.tsx'
import { balanceOf, creditPlan } from './credits.model.ts'
import { useAddCredit, useCredits } from './credits.queries.ts'

export function BalanceSection({ user }: { user: User }) {
  const credits = useCredits(user.id)
  const [adding, setAdding] = useState(false)
  return (
    <Section title="Balance" action="Add credit" onAction={() => setAdding(true)}>
      <Ready query={credits}>{(found) => <Balance {...balanceOf(user, found)} />}</Ready>
      {adding && <AddingCredit user={user} onClose={() => setAdding(false)} />}
    </Section>
  )
}

/** First the amount and the reason, and then what they will change. */
function AddingCredit({ user, onClose }: { user: User; onClose: () => void }) {
  const [draft, setDraft] = useState({ amount: '', reason: '' })
  const [ready, setReady] = useState(false)
  const add = useAddCredit(user.id)
  if (!ready) {
    return (
      <CreditForm
        draft={draft}
        currency={user.currency.toUpperCase()}
        onSubmit={(given) => {
          setDraft(given)
          setReady(true)
        }}
        onClose={onClose}
      />
    )
  }
  return (
    <ConfirmCredit
      plan={creditPlan(user, draft)}
      busy={add.isPending}
      problem={moneyProblem(add.error)}
      onConfirm={() => add.mutate(draft, { onSuccess: onClose })}
      onBack={() => setReady(false)}
      onClose={onClose}
    />
  )
}
