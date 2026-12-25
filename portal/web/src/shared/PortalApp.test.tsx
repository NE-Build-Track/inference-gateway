import { useQuery } from '@tanstack/react-query'
import { Route, Routes } from 'react-router'
import { afterEach, expect, test } from 'vitest'
import { userEvent } from 'vitest/browser'
import { render } from 'vitest-browser-react'
import { request } from '../api/request.ts'
import { ann, answers, refusal, signedOut } from '../test/answers.ts'
import { PortalApp } from './PortalApp.tsx'

function Secret() {
  const { data } = useQuery({ queryKey: ['secret'], queryFn: () => request<string>('/api/secret') })
  return <p>The secret is {data ?? 'not here'}</p>
}

const PLACES = [
  { to: '/', label: 'First' },
  { to: '/second', label: 'Second' },
]

function open() {
  return render(
    <PortalApp places={PLACES}>
      <Routes>
        <Route path="*" element={<Secret />} />
      </Routes>
    </PortalApp>,
  )
}

afterEach(() => history.replaceState(null, '', '/'))

test('signs a person in with a code, and shows the page', async () => {
  const asked = answers({
    'GET /api/session': signedOut,
    'POST /api/sign-in/code': {},
    'POST /api/sign-in': ann,
    'GET /api/secret': { body: 'forty-two' },
  })
  const page = await open()
  await page.getByLabelText('Email address').fill(' ann@example.com ')
  await userEvent.keyboard('{Enter}')
  await expect.element(page.getByLabelText('Code')).toHaveFocus()
  await expect.element(page.getByText('ann@example.com')).toBeVisible()
  await page.getByLabelText('Code').fill('123 456')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect.element(page.getByText('The secret is forty-two')).toBeVisible()
  await expect.element(page.getByText('ann@example.com')).toBeVisible()
  expect(asked.slice(1, 3)).toEqual([
    { call: 'POST /api/sign-in/code', body: { email: 'ann@example.com' } },
    { call: 'POST /api/sign-in', body: { code: '123456' } },
  ])
})

test('nothing private is asked for before signing in', async () => {
  const asked = answers({ 'GET /api/session': signedOut })
  const page = await open()
  await expect.element(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  expect(asked.map((a) => a.call)).toEqual(['GET /api/session'])
})

test('says why a code was not sent, and keeps the address', async () => {
  const words = 'Too many codes were asked for. Wait an hour'
  answers({ 'GET /api/session': signedOut, 'POST /api/sign-in/code': refusal(429, words) })
  const page = await open()
  await page.getByLabelText('Email address').fill('ann@example.com')
  await page.getByRole('button', { name: 'Send me a code' }).click()
  await expect.element(page.getByRole('alert')).toHaveTextContent(words)
  await expect.element(page.getByLabelText('Email address')).toHaveValue('ann@example.com')
})

test('a wrong code can be corrected, and another asked for', async () => {
  answers({
    'GET /api/session': signedOut,
    'POST /api/sign-in/code': {},
    'POST /api/sign-in': refusal(400, 'That code is wrong'),
  })
  const page = await open()
  await page.getByLabelText('Email address').fill('ann@example.com')
  await page.getByRole('button', { name: 'Send me a code' }).click()
  for (let i = 0; i < 2; i++) {
    await page.getByLabelText('Code').fill('111111')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect.element(page.getByRole('alert')).toHaveTextContent('That code is wrong')
    await page.getByRole('button', { name: /new code/ }).click()
    await page.getByLabelText('Email address').fill('ann@example.com')
    await page.getByRole('button', { name: 'Send me a code' }).click()
    await expect.element(page.getByRole('alert')).toHaveTextContent('')
  }
})

test('the browser checks the form before anything is sent', async () => {
  const asked = answers({ 'GET /api/session': signedOut })
  const page = await open()
  await page.getByLabelText('Email address').fill('ann')
  await page.getByRole('button', { name: 'Send me a code' }).click()
  await expect.element(page.getByLabelText('Email address')).toBeInvalid()
  expect(asked).toHaveLength(1)
})

test('a button waits while its call runs', async () => {
  answers({ 'GET /api/session': signedOut, 'POST /api/sign-in/code': new Promise<never>(() => {}) })
  const page = await open()
  await page.getByLabelText('Email address').fill('ann@example.com')
  const send = page.getByRole('button', { name: 'Send me a code' })
  await send.click()
  await expect.element(send).toBeDisabled()
})

test('signing out leaves nothing for the next person', async () => {
  const asked = answers({
    'GET /api/session': ann,
    'GET /api/secret': [{ body: "Ann's" }, { body: "Bob's" }],
    'POST /api/sign-out': {},
    'POST /api/sign-in/code': {},
    'POST /api/sign-in': { body: { email: 'bob@example.com', name: 'Bob' } },
  })
  const page = await open()
  await expect.element(page.getByText("The secret is Ann's")).toBeVisible()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByLabelText('Email address').fill('bob@example.com')
  await page.getByRole('button', { name: 'Send me a code' }).click()
  await page.getByLabelText('Code').fill('123456')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect.element(page.getByText("The secret is Bob's")).toBeVisible()
  expect(asked.filter((a) => a.call === 'GET /api/secret')).toHaveLength(2)
})

test('when access ends during a visit, the page asks to sign in again', async () => {
  answers({ 'GET /api/session': ann, 'GET /api/secret': signedOut })
  const page = await open()
  await expect.element(page.getByLabelText('Email address')).toBeVisible()
  await expect.element(page.getByText('The secret')).not.toBeInTheDocument()
})

test('a portal that is down can be tried again, and signs nobody out', async () => {
  const down = refusal(502, "The gateway isn't answering. Try again in a minute")
  answers({ 'GET /api/session': [down, down, down, ann], 'GET /api/secret': { body: 'back' } })
  const page = await open()
  await expect.element(page.getByRole('status')).toHaveTextContent('Loading')
  const notice = page.getByRole('alert')
  await expect
    .element(notice, { timeout: 6000 })
    .toHaveTextContent("The gateway isn't answering. Try again in a minute")
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect.element(page.getByText('The secret is back')).toBeVisible()
}, 12_000)

test('the menu shows where you are, and the page can be reached past it', async () => {
  answers({ 'GET /api/session': ann, 'GET /api/secret': { body: 'x' } })
  const page = await open()
  const second = page.getByRole('link', { name: 'Second' })
  await second.click()
  await expect.element(second).toHaveAttribute('aria-current', 'page')
  await expect
    .element(page.getByRole('link', { name: 'First' }))
    .not.toHaveAttribute('aria-current')
  page.getByRole('link', { name: 'Skip to the page' }).element().focus()
  await userEvent.keyboard('{Enter}')
  await expect.element(page.getByRole('main')).toHaveFocus()
})
