import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { Section } from '../../shared/ui/Section.view.tsx'
import { Account } from './Account.view.tsx'
import { Connect } from './Connect.view.tsx'
import { useAccount, useSamples } from './home.queries.ts'

export function HomePage() {
  const account = useAccount()
  const samples = useSamples()
  return (
    <>
      <PageHead title="Home" />
      <Section title="Balance">
        <Ready query={account}>{(found) => <Account {...found} />}</Ready>
      </Section>
      <Section title="Connect your program">
        <Ready query={samples}>{(found) => <Connect samples={found} />}</Ready>
      </Section>
    </>
  )
}
