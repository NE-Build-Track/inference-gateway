export type UserRow = {
  id: string
  name: string
  email: string | null
  /** What they can spend, or "Unlimited". */
  available: string
  disabled: boolean
}

export type UserTableProps = { users: UserRow[]; more: boolean; busy: boolean; onMore: () => void }

/** What the list is narrowed to. Empty means everybody. */
export type Search = { text: string; below: string }
export type FindUsersProps = { search: Search; onSearch: (search: Search) => void }

export type Billing = 'prepaid' | 'unlimited'
export type NewUser = {
  name: string
  email: string
  billing: Billing
  currency: string
  /** A first credit, or empty for none. */
  credit: string
  invite: boolean
}
export type AddUserProps = {
  draft: NewUser
  onSubmit: (user: NewUser) => void
  onClose: () => void
}
export type ConfirmUserProps = {
  name: string
  /** What will be made and sent. */
  facts: { name: string; value: string }[]
  busy: boolean
  problem: string | null
  onConfirm: () => void
  onBack: () => void
  onClose: () => void
}
export type HalfDoneProps = {
  name: string
  /** Why the rest wasn't done. */
  problem: string
  onOpen: () => void
}
export type InviteProps = {
  name: string
  email: string
  busy: boolean
  problem: string | null
  onConfirm: () => void
  onClose: () => void
}

export type UserDetails = {
  id: string
  name: string
  email: string | null
  billing: Billing
  disabled: boolean
}
export type UserChange = 'details' | 'billing' | 'access'
export type UserSummaryProps = {
  user: UserDetails
  /** Said after an invitation is sent. */
  sent: string | null
  onChange: (what: UserChange) => void
  onInvite: () => void
}
export type EditUserProps = {
  user: UserDetails
  busy: boolean
  problem: string | null
  onSubmit: (values: { name: string; email: string }) => void
  onClose: () => void
}
