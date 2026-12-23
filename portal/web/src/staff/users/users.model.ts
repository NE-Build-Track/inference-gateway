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

export function newUser({ email, ...user }: NewUser) {
  return { ...user, email: email || null }
}
