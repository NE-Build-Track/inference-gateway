import { useState } from 'react'
import type { PriceRecord } from '../../api/generated/staff.ts'
import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { ConfirmPrice } from './ConfirmPrice.view.tsx'
import { ConfirmRetire } from './ConfirmRetire.view.tsx'
import { PriceForm } from './PriceForm.view.tsx'
import { PriceTables } from './PriceTables.view.tsx'
import { emptyDraft, modelsIn, newPrice, pricePlan, priceTables } from './prices.model.ts'
import { usePrices, useRetirePrice, useSetPrice } from './prices.queries.ts'
import type { PriceRow } from './prices.types.ts'

export function PricesPage() {
  const prices = usePrices()
  const [setting, setSetting] = useState(false)
  const [retiring, setRetiring] = useState<PriceRow | null>(null)
  return (
    <>
      <PageHead title="Prices" action="Set a price" onAction={() => setSetting(true)} />
      <Ready query={prices}>
        {(found) => (
          <>
            <PriceTables {...priceTables(found)} onRetire={setRetiring} />
            {setting && <SettingPrice prices={found} onClose={() => setSetting(false)} />}
          </>
        )}
      </Ready>
      {retiring && <Retiring price={retiring} onClose={() => setRetiring(null)} />}
    </>
  )
}

type SettingPriceProps = { prices: readonly PriceRecord[]; onClose: () => void }

/** First the price, and then what it replaces. */
function SettingPrice({ prices, onClose }: SettingPriceProps) {
  const [draft, setDraft] = useState(() => emptyDraft(new Date()))
  const [ready, setReady] = useState(false)
  const set = useSetPrice()
  if (!ready) {
    return (
      <PriceForm
        draft={draft}
        models={modelsIn(prices)}
        onUnit={(unit) => setDraft({ ...draft, unit })}
        onSubmit={(given) => {
          setDraft(given)
          setReady(true)
        }}
        onClose={onClose}
      />
    )
  }
  return (
    <ConfirmPrice
      plan={pricePlan(draft, prices)}
      busy={set.isPending}
      problem={set.error?.message ?? null}
      onConfirm={() => set.mutate(newPrice(draft), { onSuccess: onClose })}
      onBack={() => {
        set.reset()
        setReady(false)
      }}
      onClose={onClose}
    />
  )
}

function Retiring({ price, onClose }: { price: PriceRow; onClose: () => void }) {
  const retire = useRetirePrice()
  return (
    <ConfirmRetire
      model={price.model}
      busy={retire.isPending}
      problem={retire.error?.message ?? null}
      onConfirm={() => retire.mutate(price.version, { onSuccess: onClose })}
      onClose={onClose}
    />
  )
}
