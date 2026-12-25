import type {
  ChoiceQuestion,
  NoulQuestion,
  ResultFor,
  ScoreQuestion,
  SystemOneRequest,
  SystemOneResult,
} from '@typesafe-ai/sdk'
import type { OpenAI } from 'openai'
import { linesOf } from '../texts/texts.model.ts'
import type { Asking, Draft, Judged, Question } from './questions.types.ts'

export const EXAMPLE = 'The parcel arrived damaged. I want my money back, and I want it today.'

export const FIRST: Draft[] = [
  { id: 1, kind: 'yes', ask: 'Does the customer need help?', options: '' },
  {
    id: 2,
    kind: 'choice',
    ask: 'Which team should answer?',
    options: 'returns\nsales\ntechnical help',
  },
  { id: 3, kind: 'score', ask: 'How upset is the customer?', options: 'calm\nannoyed\nangry' },
]

export function added(drafts: readonly Draft[]): Draft[] {
  const id = Math.max(0, ...drafts.map((draft) => draft.id)) + 1
  return [...drafts, { id, kind: 'yes', ask: '', options: '' }]
}

export function changed(drafts: readonly Draft[], id: number, change: Partial<Draft>): Draft[] {
  return drafts.map((draft) => (draft.id === id ? { ...draft, ...change } : draft))
}

export function questionsOf(drafts: readonly Draft[]): Question[] {
  return drafts.map(({ kind, ask, options }, place) => ({
    name: `question_${place + 1}`,
    kind,
    ask: ask.trim(),
    options: kind === 'yes' ? [] : [...new Set(linesOf(options))],
  }))
}

/** Why the questions can't be asked, if the browser can't tell by itself. */
export function mistakeIn(questions: readonly Question[]): string | null {
  const short = questions.findIndex(({ kind, options }) => kind !== 'yes' && options.length < 2)
  return short < 0 ? null : `Question ${short + 1} needs two different lines or more`
}

function decision({ name, kind, ask, options }: Question) {
  const asked = { name, instructions: ask }
  switch (kind) {
    case 'yes':
      return { type: 'predicate' as const, ...asked }
    case 'choice':
      return { type: 'choice' as const, ...asked, choices: options.map((value) => ({ value })) }
    case 'score':
      return { type: 'score' as const, ...asked, levels: options.map((label) => ({ label })) }
  }
}

export function decisionRequest({ model, text, questions }: Asking): OpenAI.DecisionCreateParams {
  return { model, input: text, questions: questions.map(decision) }
}

type Levels = [string, string, ...string[]]
type Judgement = NoulQuestion | ChoiceQuestion | ScoreQuestion<Levels>

function judgement({ kind, ask, options }: Question): Judgement {
  switch (kind) {
    case 'yes':
      return { type: 'noul', instructions: ask }
    case 'choice': {
      const criteria = Object.fromEntries(options.map((label) => [label, null]))
      return { type: 'choice', instructions: ask, criteria }
    }
    case 'score':
      return { type: 'score', instructions: ask, criteria: options as Levels }
  }
}

export function systemOneRequest(
  asking: Asking,
): SystemOneRequest<Record<string, Judgement>> & { model: string } {
  const { model, text, questions } = asking
  const named = questions.map((question) => [question.name, judgement(question)] as const)
  return { model, state: text, questions: Object.fromEntries(named) }
}

const yesOrNo = (name: string, share: number): Judged => ({
  name,
  verdict: share >= 0.5 ? 'Yes' : 'No',
  note: null,
  odds: [
    { label: 'Yes', share },
    { label: 'No', share: 1 - share },
  ],
})

/** A score lies between levels, so the nearest one is the answer in words. */
function scored(
  name: string,
  score: number,
  levels: { label: string; value: number; share: number }[],
): Judged {
  const far = (value: number) => Math.abs(value - score)
  const [nearest] = levels.toSorted((a, b) => far(a.value) - far(b.value))
  const [low, high] = [levels[0], levels.at(-1)]
  const number = score.toLocaleString(undefined, { maximumFractionDigits: 2 })
  return {
    name,
    verdict: nearest?.label ?? number,
    note:
      low && high
        ? `${number}, where ${low.value} is “${low.label}” and ${high.value} is “${high.label}”`
        : null,
    odds: levels.map(({ label, share }) => ({ label, share })),
  }
}

function judgedByOpenai(name: string, answer: OpenAI.Decision['answers'][number]): Judged {
  switch (answer.type) {
    case 'predicate':
      return yesOrNo(name, answer.probability)
    case 'choice': {
      const odds = answer.probabilities.map((one) => ({
        label: String(one.value),
        share: one.probability,
      }))
      return { name, verdict: String(answer.choice), note: null, odds }
    }
    case 'score': {
      const levels = answer.probabilities.map((one) => ({ ...one, share: one.probability }))
      return scored(name, answer.score, levels)
    }
    case 'refusal':
      return { name, verdict: 'The model declined to answer', note: null, odds: [] }
  }
}

/** The answers come in the order of the questions. */
export function fromDecisions({ answers }: OpenAI.Decision, questions: Question[]): Judged[] {
  return questions.flatMap(({ name }, place) => {
    const answer = answers[place]
    return answer ? [judgedByOpenai(name, answer)] : []
  })
}

function judgedByTypesafe(name: string, answer: ResultFor<Judgement>): Judged {
  switch (answer.type) {
    case 'noul':
      return yesOrNo(name, answer.noul)
    case 'choice': {
      const odds = Object.entries(answer.probabilities)
      return {
        name,
        verdict: answer.choice,
        note: null,
        odds: odds.map(([label, share]) => ({ label, share })),
      }
    }
    case 'score': {
      const shares = new Map(Object.entries<number>(answer.probabilities))
      const levels = Object.entries<string>(answer.legend).map(([value, label]) => ({
        label,
        value: Number(value),
        share: shares.get(value) ?? 0,
      }))
      return scored(name, answer.score, levels)
    }
  }
}

export function fromSystemOne({ answers }: SystemOneResult<Record<string, Judgement>>): Judged[] {
  return Object.entries(answers).map(([name, answer]) => judgedByTypesafe(name, answer))
}

/** Each answer with what was asked. */
export function answered(found: readonly Judged[], questions: readonly Question[]) {
  return found.map((answer) => ({
    ...answer,
    ask: questions.find(({ name }) => name === answer.name)?.ask ?? '',
  }))
}
