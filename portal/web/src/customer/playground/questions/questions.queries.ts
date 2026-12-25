import { answerTo, openai, typesafe } from '../../../api/sdks.ts'
import { useRun } from '../run/run.queries.ts'
import type { Ask } from '../run/run.types.ts'
import {
  decisionRequest,
  fromDecisions,
  fromSystemOne,
  systemOneRequest,
} from './questions.model.ts'
import type { Asking, Judged } from './questions.types.ts'

const decisions: Ask<Asking, Judged[]> = async (asking, { signal, began }) => {
  const client = await openai()
  const found = await answerTo(client.decisions.create(decisionRequest(asking), { signal }), began)
  return fromDecisions(found, asking.questions)
}

const systemOne: Ask<Asking, Judged[]> = async (asking, { signal, began }) => {
  const client = await typesafe()
  const found = await answerTo(client.systemOne(systemOneRequest(asking), { signal }), began)
  return fromSystemOne(found)
}

/** Has questions about a text answered, through either endpoint for it. */
export function useQuestions(api: 'decisions' | 'systemone') {
  return useRun(api === 'decisions' ? decisions : systemOne)
}
