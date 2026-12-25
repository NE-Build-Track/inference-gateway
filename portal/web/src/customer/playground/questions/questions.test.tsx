import { afterEach, expect, test } from 'vitest'
import { open } from '../../../test/playground.tsx'

afterEach(() => history.replaceState(null, '', '/'))

const DECISIONS = 'POST /api/playground/v1/decisions'
const SYSTEM_ONE = 'POST /api/playground/v1/systemone'
const ASKED = [
  'Does the customer need help?',
  'Which team should answer?',
  'How upset is the customer?',
] as const
const [help, team, upset] = ASKED

const FOUND = {
  decisions: {
    answers: [
      { type: 'predicate', name: 'question_1', probability: 0.25 },
      {
        type: 'choice',
        name: 'question_2',
        choice: 'sales',
        confidence: 0.6,
        probabilities: [
          { value: 'returns', probability: 0.3 },
          { value: 'sales', probability: 0.6 },
          { value: 'technical help', probability: 0.1 },
        ],
      },
      {
        type: 'score',
        name: 'question_3',
        score: 1.625,
        confidence: 0.7,
        probabilities: [
          { label: 'calm', value: 0, probability: 0.1 },
          { label: 'annoyed', value: 1, probability: 0.2 },
          { label: 'angry', value: 2, probability: 0.7 },
        ],
      },
    ],
  },
  'system-one': {
    answers: {
      question_1: { type: 'noul', noul: 0.25 },
      question_2: {
        type: 'choice',
        choice: 'sales',
        confidence: 0.6,
        probabilities: { returns: 0.3, sales: 0.6, 'technical help': 0.1 },
      },
      question_3: {
        type: 'score',
        score: 1.625,
        confidence: 0.7,
        legend: { 0: 'calm', 1: 'annoyed', 2: 'angry' },
        probabilities: { 0: 0.1, 1: 0.2, 2: 0.7 },
      },
    },
  },
} as const

const REQUESTS = {
  decisions: {
    input: 'It broke',
    questions: [
      { type: 'predicate', name: 'question_1', instructions: help },
      {
        type: 'choice',
        name: 'question_2',
        instructions: team,
        choices: [{ value: 'returns' }, { value: 'sales' }, { value: 'technical help' }],
      },
      {
        type: 'score',
        name: 'question_3',
        instructions: upset,
        levels: [{ label: 'calm' }, { label: 'annoyed' }, { label: 'angry' }],
      },
    ],
  },
  'system-one': {
    state: 'It broke',
    questions: {
      question_1: { type: 'noul', instructions: help },
      question_2: {
        type: 'choice',
        instructions: team,
        criteria: { returns: null, sales: null, 'technical help': null },
      },
      question_3: { type: 'score', instructions: upset, criteria: ['calm', 'annoyed', 'angry'] },
    },
  },
} as const

test.each(['decisions', 'system-one'] as const)('%s answers each question', async (slug) => {
  const { page, sent } = await open(slug, {
    [slug === 'decisions' ? DECISIONS : SYSTEM_ONE]: { body: FOUND[slug], id: 'req-1' },
  })
  await page.getByLabelText('Text to ask about').fill('It broke')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  const answers = page.getByRole('region', { name: 'Answers' })
  await expect.element(answers).toBeVisible()
  const shown = answers.getByRole('listitem').elements()
  const parts = shown.map((one) => [...one.querySelectorAll('h2, p, dt, dd')])
  expect(parts.map((found) => found.map((part) => part.textContent))).toEqual([
    [help, 'No', 'Yes', '25%', 'No', '75%'],
    [team, 'sales', 'returns', '30%', 'sales', '60%', 'technical help', '10%'],
    [upset, 'angry', '1.63, where 0 is “calm” and 2 is “angry”'].concat([
      'calm',
      '10%',
      'annoyed',
      '20%',
      'angry',
      '70%',
    ]),
  ])
  await expect.element(page.getByText('$0.001268')).toBeVisible()
  expect(sent()[0]?.body).toEqual({ model: 'talker', ...REQUESTS[slug] })
})

test('questions are added, changed and removed', async () => {
  const { page, sent } = await open('decisions', {
    [DECISIONS]: { body: { answers: [{ type: 'refusal', name: 'question_1' }] } },
  })
  await page.getByRole('button', { name: 'Remove question 3' }).click()
  await page.getByRole('button', { name: 'Remove question 1' }).click()
  await expect.element(page.getByRole('button', { name: /Remove/ })).not.toBeInTheDocument()
  await page.getByRole('button', { name: 'Add a question' }).click()
  const added = page.getByRole('group', { name: 'Question 2' })
  await added.getByLabelText('What to ask').fill(' Is it urgent? ')
  await added.getByLabelText('Kind of answer').selectOptions('Score')
  await added.getByLabelText(/Levels/).fill('no')
  const ask = page.getByRole('button', { name: 'Ask', exact: true })
  await ask.click()
  await expect
    .element(page.getByRole('alert'))
    .toHaveTextContent('Question 2 needs two different lines or more')
  expect(sent()).toEqual([])
  await added.getByLabelText(/Levels/).fill('no\nyes\nyes')
  await ask.click()
  await expect.element(page.getByText('The model declined to answer')).toBeVisible()
  await expect.element(page.getByRole('alert')).toHaveTextContent('')
  expect(sent()[0]?.body).toMatchObject({
    questions: [
      { type: 'choice', name: 'question_1', instructions: team },
      {
        type: 'score',
        name: 'question_2',
        instructions: 'Is it urgent?',
        levels: [{ label: 'no' }, { label: 'yes' }],
      },
    ],
  })
})

test('a likely yes is a yes, and a score without levels is only a number', async () => {
  const { page } = await open('decisions', {
    [DECISIONS]: {
      body: {
        answers: [
          { type: 'predicate', name: null, probability: 0.5 },
          { type: 'choice', name: null, choice: true, confidence: 1, probabilities: [] },
          { type: 'score', name: null, score: 1.5, confidence: 1, probabilities: [] },
        ],
      },
    },
  })
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect.element(page.getByRole('region', { name: 'Answers' })).toBeVisible()
  const verdicts = [...document.querySelectorAll('.verdict')].map((one) => one.textContent)
  expect(verdicts).toEqual(['Yes', 'true', '1.5'])
})
