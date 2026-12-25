import { Share } from '../../../shared/ui/Share.view.tsx'
import type { JudgedProps } from './questions.types.ts'

/** Each question with its answer, and how likely every other answer was. */
export function JudgedList({ answers }: JudgedProps) {
  return (
    <ol className="judged">
      {answers.map((answer) => (
        <li key={answer.name}>
          <h2>{answer.ask}</h2>
          <p className="verdict">{answer.verdict}</p>
          {answer.note && <p className="hint">{answer.note}</p>}
          <dl>
            {answer.odds.map(({ label, share }) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>
                  <Share share={share} />
                </dd>
              </div>
            ))}
          </dl>
        </li>
      ))}
    </ol>
  )
}
