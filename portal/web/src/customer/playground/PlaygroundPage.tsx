import { useParams, useSearchParams } from 'react-router'
import { NotFound } from '../../shared/ui/NotFound.view.tsx'
import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { useAccount } from '../home/home.queries.ts'
import { ModelPicker } from './ModelPicker.view.tsx'
import { PANELS } from './panels.tsx'
import { groupsOf, offersFor, SDKS, toolAt } from './playground.model.ts'
import { useOffers } from './playground.queries.ts'
import type { Offer, Tool } from './playground.types.ts'
import { ToolList } from './ToolList.view.tsx'

function Tried({ tool, offers }: { tool: Tool; offers: readonly Offer[] }) {
  const [address, setAddress] = useSearchParams()
  const account = useAccount()
  const fitting = offersFor(offers, tool)
  const asked = address.get('model')
  const offer = fitting.find(({ model }) => model === asked) ?? fitting[0] ?? null
  const Panel = PANELS[tool.slug]
  if (tool.endpoint !== null && !offer) {
    return <p className="empty">No model serves this endpoint right now.</p>
  }
  return (
    <>
      {offer && (
        <ModelPicker
          model={offer.model}
          models={fitting.map(({ model }) => model)}
          price={offer.price}
          available={account.data?.balance?.available ?? null}
          onPick={(model) => setAddress({ model }, { replace: true })}
        />
      )}
      {Panel && <Panel key={tool.slug} tool={tool} offer={offer} />}
    </>
  )
}

/** Tries any endpoint with its own SDK. */
export function PlaygroundPage() {
  const { slug = 'chat' } = useParams()
  const tool = toolAt(slug)
  const offers = useOffers()
  if (!tool) return <NotFound />
  return (
    <Ready query={offers}>
      {(found) => (
        <div className="playground">
          <ToolList groups={groupsOf(found, tool)} />
          <div className="tool">
            <PageHead title={`${SDKS[tool.sdk]}: ${tool.name}`} />
            <p>{tool.about}</p>
            <Tried tool={tool} offers={found} />
          </div>
        </div>
      )}
    </Ready>
  )
}
