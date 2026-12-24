import { useState } from 'react'
import type { AllowanceRecord } from '../../api/generated/staff.ts'
import { moneyProblem } from '../../shared/operation.ts'
import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { Section } from '../../shared/ui/Section.view.tsx'
import { AdditionForm } from './AdditionForm.view.tsx'
import { Allowance } from './Allowance.view.tsx'
import { ConfirmAddition } from './ConfirmAddition.view.tsx'
import { additionPlan, allowanceOf, runnersOf } from './network.model.ts'
import { useAddToAllowance, useAllowance, useRunners } from './network.queries.ts'
import { Runners } from './Runners.view.tsx'

export function NetworkPage() {
  const runners = useRunners()
  return (
    <>
      <PageHead title="Network" />
      <AllowanceSection />
      <Section title="Runners">
        <Ready query={runners}>{(found) => <Runners {...runnersOf(found)} />}</Ready>
      </Section>
    </>
  )
}

function AllowanceSection() {
  const allowance = useAllowance()
  const [adding, setAdding] = useState(false)
  return (
    <Section
      title="Allowance"
      {...(allowance.data && { action: 'Add to the allowance', onAction: () => setAdding(true) })}
    >
      <Ready query={allowance}>
        {(found) => (
          <>
            <Allowance {...allowanceOf(found)} />
            {adding && <Adding allowance={found} onClose={() => setAdding(false)} />}
          </>
        )}
      </Ready>
    </Section>
  )
}

/** First the amount, and then what it will change. */
function Adding({ allowance, onClose }: { allowance: AllowanceRecord; onClose: () => void }) {
  const [amount, setAmount] = useState('')
  const [ready, setReady] = useState(false)
  const add = useAddToAllowance()
  if (!ready) {
    return (
      <AdditionForm
        amount={amount}
        currency={allowance.currency.toUpperCase()}
        onSubmit={(given) => {
          setAmount(given.amount)
          setReady(true)
        }}
        onClose={onClose}
      />
    )
  }
  return (
    <ConfirmAddition
      plan={additionPlan(allowance, amount)}
      busy={add.isPending}
      problem={moneyProblem(add.error)}
      onConfirm={() => add.mutate(amount, { onSuccess: onClose })}
      onBack={() => setReady(false)}
      onClose={onClose}
    />
  )
}
