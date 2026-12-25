import { Link } from 'react-router'
import { Facts } from '../../shared/ui/Facts.view.tsx'
import { Section } from '../../shared/ui/Section.view.tsx'
import { Table } from '../../shared/ui/Table.view.tsx'
import { Title } from '../../shared/ui/Title.view.tsx'
import { When } from '../../shared/ui/When.view.tsx'
import type { RequestViewProps } from './requests.types.ts'

const ENTRIES = [
  { name: 'When' },
  { name: 'What' },
  { name: 'Reason' },
  { name: 'Amount', number: true },
]

export function RequestView({ request, looking, lookup, onCorrect, onLookUp }: RequestViewProps) {
  const user = (
    <Link to={`/users/${encodeURIComponent(request.user.id)}`}>
      <bdi>{request.user.name}</bdi>
    </Link>
  )
  return (
    <>
      <Title>Request</Title>
      <p>
        <Link to="/requests">All requests</Link>
      </p>
      <h1>
        Request of <When at={request.at} />
      </h1>
      <Facts
        facts={[
          { name: 'User', value: user },
          { name: 'Model', value: request.model },
          { name: 'Outcome', value: request.outcome },
          ...request.used,
        ]}
      />
      <Section title="Charge" action="Correct the charge" onAction={onCorrect}>
        <Facts big facts={[{ name: 'The customer pays', value: request.charge }]} />
        <Table caption="How it came about" columns={ENTRIES} empty="Nothing is charged so far.">
          {request.entries.map((entry) => (
            <tr key={entry.id}>
              <td>
                <When at={entry.at} />
              </td>
              <td>{entry.what}</td>
              <td>{entry.reason}</td>
              <td className="number">{entry.amount}</td>
            </tr>
          ))}
        </Table>
      </Section>
      <Section title="Network cost" action="Look it up again" busy={looking} onAction={onLookUp}>
        <Facts big facts={[{ name: 'You pay', value: request.cost }]} />
        <p>{request.costNote}</p>
        <p role="status">{lookup}</p>
        {request.attempts && (
          <details>
            <summary>The engine's own records</summary>
            {/* biome-ignore lint/a11y/noNoninteractiveTabindex: Safari can't scroll it otherwise. */}
            <pre tabIndex={0}>{request.attempts}</pre>
          </details>
        )}
      </Section>
      <Facts facts={request.trail} />
    </>
  )
}
