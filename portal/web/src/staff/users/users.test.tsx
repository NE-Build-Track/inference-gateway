import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { userEvent } from 'vitest/browser'
import { render } from 'vitest-browser-react'
import type { User } from '../../api/generated/staff.ts'
import { answers, refusal, ann as zoe } from '../../test/answers.ts'
import { StaffApp } from '../StaffApp.tsx'

const ann: User = {
  id: 'user_1',
  name: 'Ann',
  email: 'ann@example.com',
  disabled: false,
  billing: 'prepaid',
  currency: 'usd',
  balance: '5.000000000',
  held: '0.05',
  available: '4.950000000',
}
const bob: User = { ...ann, id: 'user_2', name: 'Bob', email: null, disabled: true }
const op: User = { ...ann, id: 'user_3', name: 'Operator', billing: 'unlimited' }
const LIST = 'GET /api/users?limit=50'
const page1 = { data: [ann, bob], has_more: true }
const key = {
  id: 'key_1',
  user_id: 'user_1',
  name: 'Laptop',
  scopes: ['inference', 'reports'],
  created: 1_790_000_000,
  expires: null,
  revoked: false,
}
const credit = {
  id: 'op-1',
  user_id: 'user_1',
  amount: '5.000000000',
  currency: 'usd',
  reason: 'Invoice 7',
  created: 1_790_000_000,
}
const later = {
  ...credit,
  id: 'op-2',
  amount: '-1.000000000',
  reason: 'Refund',
  created: 1_790_009_000,
}
const COPY = "Your browser didn't allow it. Select the key and copy it yourself"

type Given = Parameters<typeof answers>[0]

function open(path: string, given: Given) {
  const asked = answers({ 'GET /api/session': zoe, ...given })
  history.replaceState(null, '', path)
  return { asked, sent: () => asked.filter((a) => !a.call.startsWith('GET')) }
}

function openAnn(given: Given = {}) {
  return open('/users/user_1', {
    'GET /api/users/user_1': { body: ann },
    'GET /api/users/user_1/credits': { body: { data: [credit, later] } },
    'GET /api/users/user_1/keys': { body: { data: [key] } },
    ...given,
  })
}

beforeEach(() => {
  vi.spyOn(crypto, 'randomUUID').mockReturnValue('0-0-0-0-1')
})
afterEach(() => history.replaceState(null, '', '/'))

const cells = (row: { element: () => Element }) =>
  [...row.element().children].map((cell) => cell.textContent)

test('lists users with what each can spend, and more on request', async () => {
  open('/users', {
    [LIST]: { body: page1 },
    [`${LIST}&after=user_2`]: { body: { data: [op], has_more: false } },
  })
  const page = await render(<StaffApp />)
  await expect.element(page.getByRole('row', { name: /^Ann / })).toBeVisible()
  expect(cells(page.getByRole('row', { name: /^Ann / }))).toEqual([
    'Ann',
    'ann@example.com',
    'Active',
    '$4.95',
  ])
  expect(cells(page.getByRole('row', { name: /^Bob / }))).toEqual([
    'Bob',
    'None',
    'Disabled',
    '$4.95',
  ])
  expect(document.title).toBe('Users · Relaywell')
  await page.getByRole('button', { name: 'Show more' }).click()
  await expect.element(page.getByRole('row', { name: /^Operator / })).toBeVisible()
  expect(cells(page.getByRole('row', { name: /^Operator / })).at(-1)).toBe('Unlimited')
  await expect.element(page.getByRole('row', { name: /^Ann / })).toBeVisible()
  await expect.element(page.getByRole('button', { name: 'Show more' })).not.toBeInTheDocument()
})

test('a search is in the address, and going back undoes it', async () => {
  open('/users', {
    [LIST]: { body: { data: [ann], has_more: false } },
    [`${LIST}&search=b%26b&balance_below=2.5`]: { body: { data: [], has_more: false } },
  })
  const page = await render(<StaffApp />)
  await page.getByLabelText('Name, email address or ID').fill(' b&b ')
  await page.getByLabelText('Balance below').fill('2.5')
  await page.getByRole('button', { name: 'Find' }).click()
  await expect.element(page.getByText('Nobody was found.')).toBeVisible()
  expect(location.search).toBe('?search=b%26b&below=2.5')
  history.back()
  await expect.element(page.getByRole('row', { name: /^Ann / })).toBeVisible()
  await expect.element(page.getByLabelText('Balance below')).toHaveValue('')
})

test('an amount that is not one is never sent', async () => {
  const { asked } = open('/users', { [LIST]: { body: page1 } })
  const page = await render(<StaffApp />)
  await page.getByLabelText('Balance below').fill('lots')
  await page.getByRole('button', { name: 'Find' }).click()
  await expect.element(page.getByLabelText('Balance below')).toBeInvalid()
  expect(asked.filter((a) => a.call.includes('below'))).toEqual([])
})

const added = {
  [LIST]: { body: page1 },
  'POST /api/users': { status: 201, body: ann },
  'GET /api/users/user_1': { body: ann },
  'GET /api/users/user_1/credits': { body: { data: [] } },
  'GET /api/users/user_1/keys': { body: { data: [] } },
}
const user = { name: 'Ann', email: null, billing: 'prepaid', currency: 'USD' }
const first = { amount: '20', reason: 'First credit', operation_id: '0-0-0-0-1' }

/** Fills the form, and gives the dialog that asks before anything is done. */
async function toBeAdded(page: Awaited<ReturnType<typeof render>>, fields: Record<string, string>) {
  await page.getByRole('button', { name: 'Add a user' }).click()
  const form = page.getByRole('dialog', { name: 'Add a user' })
  await expect.element(form.getByLabelText('Name')).toHaveFocus()
  for (const [label, value] of Object.entries(fields)) await form.getByLabelText(label).fill(value)
  await form.getByRole('button', { name: 'Continue' }).click()
  return page.getByRole('dialog', { name: 'Add Ann?' })
}

const factsIn = (dialog: { getByRole: (role: 'definition') => { elements: () => Element[] } }) =>
  dialog
    .getByRole('definition')
    .elements()
    .map((fact) => fact.textContent)

test('adds a user without an address, and goes to their page', async () => {
  const { sent } = open('/users', {
    ...added,
    'POST /api/users': [refusal(409, 'The gateway says no'), { status: 201, body: ann }],
  })
  const page = await render(<StaffApp />)
  const asking = await toBeAdded(page, { Name: 'Ann' })
  await expect.element(asking).toBeVisible()
  expect(factsIn(asking)).toEqual(["None, so they can't sign in", 'Prepaid', 'None', 'None'])
  expect(sent()).toEqual([])
  await asking.getByRole('button', { name: 'Add' }).click()
  await expect.element(asking.getByRole('alert')).toHaveTextContent('The gateway says no')
  // Going back keeps what was typed, and forgets the problem.
  await asking.getByRole('button', { name: 'Back' }).click()
  const form = page.getByRole('dialog', { name: 'Add a user' })
  await expect.element(form.getByLabelText('Name')).toHaveValue('Ann')
  await form.getByLabelText('Unlimited').click()
  await form.getByRole('button', { name: 'Continue' }).click()
  await expect.element(asking).toBeVisible()
  await expect.element(asking.getByText('The gateway says no')).not.toBeInTheDocument()
  await asking.getByRole('button', { name: 'Add' }).click()
  await expect.element(page.getByRole('heading', { name: 'Ann' })).toBeVisible()
  await expect.element(page.getByText('There are no keys yet.')).toBeVisible()
  expect(sent()).toEqual([
    { call: 'POST /api/users', body: user },
    { call: 'POST /api/users', body: { ...user, billing: 'unlimited' } },
  ])
})

const FIELDS = {
  Name: 'Ann',
  'Email address (optional)': ann.email ?? '',
  'First credit (optional)': '20',
}

test('a new user gets their credit first, and then the invitation', async () => {
  const { sent } = open('/users', {
    ...added,
    'POST /api/users/user_1/credits': { status: 201, body: ann },
    'POST /api/users/user_1/invitation': {},
  })
  const page = await render(<StaffApp />)
  const asking = await toBeAdded(page, FIELDS)
  await expect.element(asking).toBeVisible()
  expect(factsIn(asking)).toEqual([
    'ann@example.com',
    'Prepaid',
    '$20.00',
    'Goes to ann@example.com',
  ])
  await asking.getByRole('button', { name: 'Add' }).click()
  await expect.element(page.getByRole('heading', { name: 'Ann' })).toBeVisible()
  expect(sent()).toEqual([
    { call: 'POST /api/users', body: { ...user, email: 'ann@example.com' } },
    { call: 'POST /api/users/user_1/credits', body: first },
    { call: 'POST /api/users/user_1/invitation', body: undefined },
  ])
})

test('if the credit fails, the user is there, and nobody is invited to an empty account', async () => {
  const { sent } = open('/users', {
    ...added,
    'POST /api/users/user_1/credits': refusal(502, "The gateway isn't answering"),
  })
  const page = await render(<StaffApp />)
  const asking = await toBeAdded(page, FIELDS)
  await asking.getByRole('button', { name: 'Add' }).click()
  const half = page.getByRole('dialog', { name: 'Ann was added, but not all is done' })
  await expect.element(half.getByRole('alert')).toHaveTextContent("The gateway isn't answering")
  await half.getByRole('button', { name: 'Go on' }).click()
  await expect.element(page.getByRole('heading', { name: 'Ann' })).toBeVisible()
  expect(sent().map((one) => one.call)).toEqual([
    'POST /api/users',
    'POST /api/users/user_1/credits',
  ])
})

test('an invitation is only sent if it is wanted', async () => {
  const { sent } = open('/users', added)
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Add a user' }).click()
  await page.getByLabelText('Send an invitation').click()
  await page.getByRole('button', { name: 'Cancel' }).click()
  const asking = await toBeAdded(page, {
    Name: 'Ann',
    'Email address (optional)': 'ann@example.com',
  })
  await asking.getByRole('button', { name: 'Back' }).click()
  await page.getByLabelText('Send an invitation').click()
  await page.getByRole('button', { name: 'Continue' }).click()
  await asking.getByRole('button', { name: 'Add' }).click()
  await expect.element(page.getByText('There are no keys yet.')).toBeVisible()
  expect(sent().map((one) => one.call)).toEqual(['POST /api/users'])
})

test('an invitation can be sent again, and says when it was', async () => {
  const { sent } = openAnn({
    'POST /api/users/user_1/invitation': [refusal(502, "The email couldn't be sent"), {}],
  })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Send an invitation' }).click()
  const dialog = page.getByRole('dialog', { name: 'Invite Ann?' })
  await expect.element(dialog.getByText(/An email goes to ann@example.com/)).toBeVisible()
  await dialog.getByRole('button', { name: 'Send' }).click()
  await expect.element(dialog.getByRole('alert')).toHaveTextContent("The email couldn't be sent")
  await dialog.getByRole('button', { name: 'Send' }).click()
  await expect.element(dialog).not.toBeInTheDocument()
  await expect
    .element(page.getByRole('status'))
    .toHaveTextContent('The invitation was sent to ann@example.com')
  expect(sent()).toHaveLength(2)
})

test.each([{ email: null }, { disabled: true }])('nobody can invite a user with %o', async (is) => {
  openAnn({ 'GET /api/users/user_1': { body: { ...ann, ...is } } })
  const page = await render(<StaffApp />)
  await expect.element(page.getByRole('heading', { name: 'Ann' })).toBeVisible()
  await expect
    .element(page.getByRole('button', { name: 'Send an invitation' }))
    .not.toBeInTheDocument()
})

test('Escape closes a dialog, and the focus goes back to its button', async () => {
  open('/users', { [LIST]: { body: page1 } })
  const page = await render(<StaffApp />)
  const add = page.getByRole('button', { name: 'Add a user' })
  await add.click()
  await expect.element(page.getByRole('dialog')).toBeVisible()
  await userEvent.keyboard('{Escape}')
  await expect.element(page.getByRole('dialog')).not.toBeInTheDocument()
  await expect.element(add).toHaveFocus()
  await add.click()
  await page.getByRole('button', { name: 'Cancel' }).click()
  await expect.element(page.getByRole('dialog')).not.toBeInTheDocument()
})

test('shows the balance, what is held, and the newest credit first', async () => {
  openAnn({ 'GET /api/users/user_1': { body: { ...ann, email: null, disabled: true } } })
  const page = await render(<StaffApp />)
  await expect.element(page.getByRole('heading', { name: 'Ann' })).toBeVisible()
  expect(document.title).toBe('Ann · Relaywell')
  const credits = page.getByRole('region', { name: 'Credits, the newest first' })
  await expect.element(credits).toBeVisible()
  const facts = page.getByRole('definition').elements()
  expect(facts.map((fact) => fact.textContent)).toEqual([
    'None',
    'Prepaid',
    'user_1',
    '$4.95',
    '$5.00',
    '$0.05',
  ])
  const rows = credits.getByRole('row').elements().slice(1)
  expect(rows.map((row) => [...row.children].slice(1).map((cell) => cell.textContent))).toEqual([
    ['Refund', '-$1.00'],
    ['Invoice 7', '$5.00'],
  ])
  await page.getByRole('button', { name: 'Change name or address' }).click()
  await expect.element(page.getByLabelText('Email address (optional)')).toHaveValue('')
})

test("changes a user's name and address", async () => {
  const { sent } = openAnn({ 'PATCH /api/users/user_1': { body: ann } })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Change name or address' }).click()
  await expect
    .element(page.getByLabelText('Email address (optional)'))
    .toHaveValue('ann@example.com')
  await page.getByLabelText('Name').fill('Ann B')
  await page.getByLabelText('Email address (optional)').fill('')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect.element(page.getByRole('dialog')).not.toBeInTheDocument()
  expect(sent()).toEqual([
    { call: 'PATCH /api/users/user_1', body: { name: 'Ann B', email: null } },
  ])
})

test.each([
  ['Disable', 'Disable Ann?', ann, { disabled: true }],
  ['Enable', 'Enable Ann?', { ...ann, disabled: true }, { disabled: false }],
  ['Make unlimited', 'Make Ann unlimited?', ann, { billing: 'unlimited' }],
  [
    'Make prepaid',
    'Make Ann prepaid?',
    { ...ann, billing: 'unlimited' as const },
    { billing: 'prepaid' },
  ],
])('%s asks first, and Enter alone changes nothing', async (action, question, user, body) => {
  const { sent } = openAnn({
    'GET /api/users/user_1': { body: user },
    'PATCH /api/users/user_1': [refusal(502, 'Try again'), { body: user }],
  })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: action }).click()
  const dialog = page.getByRole('dialog', { name: question })
  await expect.element(dialog).toBeVisible()
  await userEvent.keyboard('{Enter}')
  await expect.element(dialog).not.toBeInTheDocument()
  expect(sent()).toEqual([])
  await page.getByRole('button', { name: action }).click()
  await dialog.getByRole('button', { name: action }).click()
  await expect.element(dialog.getByRole('alert')).toHaveTextContent('Try again')
  await dialog.getByRole('button', { name: action }).click()
  await expect.element(dialog).not.toBeInTheDocument()
  expect(sent().at(-1)).toEqual({ call: 'PATCH /api/users/user_1', body })
})

test('credit shows what will change, and a repeated try carries the same ID', async () => {
  const { asked, sent } = openAnn({
    'POST /api/users/user_1/credits': [refusal(502, "The gateway isn't answering"), {}],
  })
  const page = await render(<StaffApp />)
  await expect.element(page.getByText('Invoice 7')).toBeVisible()
  await page.getByRole('button', { name: 'Add credit' }).click()
  await page.getByLabelText('Amount in USD').fill('0')
  await page.getByLabelText('Reason').fill('Invoice 8')
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect.element(page.getByLabelText('Amount in USD')).toBeInvalid()
  await page.getByLabelText('Amount in USD').fill('20.000000001')
  await page.getByRole('button', { name: 'Continue' }).click()
  const dialog = page.getByRole('dialog', { name: 'Give Ann $20.000000001?' })
  await expect.element(dialog.getByText('$25.000000001')).toBeVisible()
  await dialog.getByRole('button', { name: /Change the amount/ }).click()
  await expect.element(page.getByLabelText('Reason')).toHaveValue('Invoice 8')
  await page.getByRole('button', { name: 'Continue' }).click()
  expect(sent()).toEqual([])
  vi.mocked(crypto.randomUUID).mockReturnValue('0-0-0-0-2')
  const give = dialog.getByRole('button', { name: 'Give $20.000000001' })
  await give.click()
  await expect.element(dialog.getByRole('alert')).toHaveTextContent("The gateway isn't answering")
  await give.click()
  await expect.element(dialog).not.toBeInTheDocument()
  const call = {
    call: 'POST /api/users/user_1/credits',
    body: { amount: '20.000000001', reason: 'Invoice 8', operation_id: '0-0-0-0-1' },
  }
  expect(sent()).toEqual([call, call])
  // Both the balance and the list were read again, also after the try that seemed to fail.
  const read = asked.filter((a) => a.call === 'GET /api/users/user_1').length
  expect(read).toBeGreaterThanOrEqual(3)
})

test('a problem is shown at once, also while nothing else answers', async () => {
  openAnn({
    'GET /api/users/user_1': [{ body: ann }, new Promise<never>(() => {})],
    'PATCH /api/users/user_1': refusal(502, "The gateway isn't answering"),
  })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Disable' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Disable' }).click()
  await expect.element(dialog.getByRole('alert')).toHaveTextContent("The gateway isn't answering")
  await expect.element(dialog.getByRole('button', { name: 'Disable' })).toBeEnabled()
})

test('taking credit back says so, and a used ID says that the earlier try went through', async () => {
  openAnn({ 'POST /api/users/user_1/credits': refusal(409, 'Conflicting credit operation ID') })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Add credit' }).click()
  await page.getByLabelText('Amount in USD').fill('-7')
  await page.getByLabelText('Reason').fill('Wrong user')
  await page.getByRole('button', { name: 'Continue' }).click()
  const dialog = page.getByRole('dialog', { name: 'Take $7.00 from Ann?' })
  await expect.element(dialog.getByText('-$2.00')).toBeVisible()
  await dialog.getByRole('button', { name: 'Take $7.00' }).click()
  await expect
    .element(dialog.getByRole('alert'))
    .toHaveTextContent(
      'An earlier try went through after all. Close this, and look at the list before you try again',
    )
  await userEvent.keyboard('{Escape}')
  await expect.element(dialog).not.toBeInTheDocument()
})

test("a new key's secret is shown once, and can be copied", async () => {
  const { sent } = openAnn({
    'POST /api/users/user_1/keys': [
      refusal(400, 'expires must be in the future'),
      { status: 201, body: { key_id: 'key_2', secret: 'sk-new' } },
    ],
  })
  const copy = vi.spyOn(navigator.clipboard, 'writeText')
  copy.mockRejectedValueOnce(new Error('no')).mockResolvedValueOnce()
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Create a key' }).click()
  await page.getByLabelText('Name').fill('Server')
  await page.getByLabelText("Call models, and read its owner's usage").click()
  await page.getByLabelText('Last day (optional)').fill('2099-12-31')
  await page.getByRole('button', { name: 'Create' }).click()
  await expect.element(page.getByRole('alert')).toHaveTextContent('expires must be in the future')
  await page.getByRole('button', { name: 'Create' }).click()
  const dialog = page.getByRole('dialog', { name: 'Copy the new key now' })
  await expect.element(dialog.getByText('sk-new')).toBeVisible()
  await dialog.getByRole('button', { name: 'Copy' }).click()
  await expect.element(dialog.getByRole('status')).toHaveTextContent(COPY)
  await dialog.getByRole('button', { name: 'Copy' }).click()
  await expect.element(dialog.getByRole('status')).toHaveTextContent('Copied')
  expect(copy).toHaveBeenCalledWith('sk-new')
  await dialog.getByRole('button', { name: 'I have it' }).click()
  await expect.element(page.getByText('sk-new')).not.toBeInTheDocument()
  expect(sent()[1]?.body).toEqual({
    name: 'Server',
    scopes: ['inference', 'reports'],
    expires: Date.parse('2100-01-01T05:00:00Z') / 1000,
  })
})

test('a key is replaced or revoked after asking', async () => {
  const { sent } = openAnn({
    'POST /api/keys/key_1/rotate': { status: 201, body: { key_id: 'key_2', secret: 'sk-next' } },
    'POST /api/keys/key_1/revoke': [refusal(404, 'Unknown key'), {}],
  })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Replace Laptop' }).click()
  await expect.element(page.getByText(/The old one stops working at once/)).toBeVisible()
  await page.getByRole('button', { name: 'Replace' }).click()
  await expect.element(page.getByText('sk-next')).toBeVisible()
  await page.getByRole('button', { name: 'I have it' }).click()
  await page.getByRole('button', { name: 'Revoke Laptop' }).click()
  const revoke = page.getByRole('button', { name: 'Revoke' })
  await revoke.click()
  await expect.element(page.getByRole('alert')).toHaveTextContent('Unknown key')
  await revoke.click()
  await expect.element(page.getByRole('dialog')).not.toBeInTheDocument()
  expect(sent().map((a) => a.call)).toEqual([
    'POST /api/keys/key_1/rotate',
    'POST /api/keys/key_1/revoke',
    'POST /api/keys/key_1/revoke',
  ])
})

test('an ID in a link cannot lead a call somewhere else', async () => {
  const { asked } = open('/users/..%2Fprices%3Fx', {
    'GET /api/users/..%2Fprices%3Fx': refusal(404, 'There is no such page'),
  })
  const page = await render(<StaffApp />)
  await expect.element(page.getByRole('alert')).toHaveTextContent('There is no such page')
  expect(asked.map((a) => a.call)).toEqual(['GET /api/session', 'GET /api/users/..%2Fprices%3Fx'])
})

test('a user that does not exist is said to be unknown', async () => {
  open('/users/nobody', { 'GET /api/users/nobody': refusal(404, 'Unknown user') })
  const page = await render(<StaffApp />)
  await expect.element(page.getByRole('alert')).toHaveTextContent('Unknown user')
})
