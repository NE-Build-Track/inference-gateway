import type { ListUsersParams, User } from '../../api/generated/staff.ts'
import { money } from '../../shared/money/money.model.ts'
import type { NewUser, Search, UserDetails, UserRow } from './users.types.ts'

export function userRow(user: User): UserRow {
  return {
    id: user.id,
    name: user.name,
    email: user.email,
    available: user.billing === 'unlimited' ? 'Unlimited' : money(user.available, user.currency),
    disabled: user.disabled,
  }
}

export function userDetails({ id, name, email, billing, disabled }: User): UserDetails {
  return { id, name, email, billing, disabled }
}

/** The search is in the page's address, so that it can be kept, shared and gone back to. */
export function searchIn(address: URLSearchParams): Search {
  return { text: address.get('search') ?? '', below: address.get('below') ?? '' }
}

export function addressOf({ text, below }: Search): Record<string, string> {
  return { ...(text && { search: text }), ...(below && { below }) }
}

export function listing({ text, below }: Search, after: string | null): ListUsersParams {
  return {
    limit: 50,
    ...(text && { search: text }),
    ...(below && { balance_below: below }),
    ...(after && { after }),
  }
}

export const EMPTY: NewUser = {
  name: '',
  email: '',
  billing: 'prepaid',
  currency: 'USD',
  credit: '',
  invite: true,
}

export function newUser({ name, email, billing, currency }: NewUser) {
  return { name, email: email || null, billing, currency }
}

/** Nobody can be invited without an address. */
export function invites({ email, invite }: NewUser): boolean {
  return invite && email !== ''
}

/** What adding a user will do, to be read before it is confirmed. */
export function addPlan(draft: NewUser) {
  const { email, billing, currency, credit } = draft
  return [
    { name: 'Email address', value: email || "None, so they can't sign in" },
    { name: 'Billing', value: billing === 'prepaid' ? 'Prepaid' : 'Unlimited' },
    { name: 'First credit', value: credit ? money(credit, currency) : 'None' },
    { name: 'Invitation', value: invites(draft) ? `Goes to ${email}` : 'None' },
  ]
}
