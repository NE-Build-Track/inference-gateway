import { Facts } from '../../../shared/ui/Facts.view.tsx'
import { Table } from '../../../shared/ui/Table.view.tsx'
import type { TranscriptProps } from './media.types.ts'

const COLUMNS = [{ name: 'From' }, { name: 'To' }, { name: 'Words' }]

export function Transcript({ text, timed, file }: TranscriptProps) {
  return (
    <>
      {timed ? (
        <>
          <Facts facts={timed.facts} />
          <Table caption="What is said, and when" columns={COLUMNS} empty="Nothing is said.">
            {timed.parts.map((part) => (
              <tr key={part.key}>
                <td>{part.from}</td>
                <td>{part.to}</td>
                <td>{part.text}</td>
              </tr>
            ))}
          </Table>
        </>
      ) : (
        <p className="kept">{text || 'Nothing is said.'}</p>
      )}
      {file && (
        <a href={file.href} download={file.name}>
          Download {file.name}
        </a>
      )}
    </>
  )
}
