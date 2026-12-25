import { afterEach, expect, test } from 'vitest'
import { refusal } from '../../../test/answers.ts'
import { open } from '../../../test/playground.tsx'

afterEach(() => history.replaceState(null, '', '/'))

const claude = (id: string, created_at: string) => ({
  type: 'model',
  id,
  display_name: `The ${id}`,
  created_at,
})
const LISTS = {
  models: [{ object: 'list', data: [{ id: 'org/a', owned_by: 'livepeer' }] }, 'Owned by livepeer'],
  'anthropic-models': [{ data: [claude('org/a', '2026-10-09T00:00:00Z')] }, 'The org/a'],
  'typesafe-models': [
    { models: [{ name: 'org/a', description: 'Decides', release_date: '2026-10-09' }] },
    'Decides',
  ],
} as const

const LIST = 'GET /api/playground/v1/models'

test.each(Object.entries(LISTS))('%s lists them as that SDK does', async (slug, [body, about]) => {
  const { page } = await open(slug, { [LIST]: { body } })
  await page.getByRole('button', { name: 'Ask' }).click()
  const row = page.getByRole('row').filter({ hasText: 'org/a' })
  await expect.element(row.getByRole('cell', { name: about })).toBeVisible()
  const released = slug === 'models' ? 'Not known' : 'Oct 9, 2026'
  await expect.element(row.getByRole('cell', { name: released })).toBeVisible()
  await expect.element(page.getByText('Free', { exact: true })).toBeVisible()
  if (slug === 'typesafe-models') {
    await expect.element(page.getByText('There is nothing to fill in.')).toBeVisible()
  }
})

test.each([
  ['models', { id: 'org/a', owned_by: 'livepeer' }, 'Owned by livepeer'],
  ['anthropic-models', claude('org/a', '1970-01-01T00:00:00Z'), 'The org/a'],
])('%s finds one by its name', async (slug, body, about) => {
  const { page } = await open(slug, { [`${LIST}/org%2Fa`]: { body } })
  await page.getByLabelText(/One model's name/).fill('org/a')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect.element(page.getByRole('cell', { name: about })).toBeVisible()
  await expect.element(page.getByRole('cell', { name: 'Not known' })).toBeVisible()
})

test('says when there is no such model, or none at all', async () => {
  const { page } = await open('models', {
    [`${LIST}/x`]: refusal(404, 'Unknown model'),
    [LIST]: { body: { object: 'list', data: [] } },
  })
  const name = page.getByLabelText(/One model's name/)
  await name.fill('x')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect.element(page.getByRole('alert')).toHaveTextContent('Unknown model')
  await name.fill('')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect.element(page.getByText('No model can be used right now.')).toBeVisible()
})

test('an answer stays with the endpoint that gave it', async () => {
  const { page } = await open('models', { [LIST]: { body: LISTS.models[0] } })
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect.element(page.getByRole('table')).toBeVisible()
  await page.getByText('All endpoints').click()
  await page
    .getByRole('region', { name: 'Anthropic' })
    .getByRole('link', { name: 'Models' })
    .click()
  await expect.element(page.getByRole('heading', { name: 'Anthropic: Models' })).toBeVisible()
  await expect.element(page.getByRole('table')).not.toBeInTheDocument()
})

test('a date that is no date is not known', async () => {
  const card = { name: 'org/a', description: 'Decides', release_date: 'soon' }
  const { page } = await open('typesafe-models', { [LIST]: { body: { models: [card] } } })
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect.element(page.getByRole('cell', { name: 'Not known' })).toBeVisible()
})
