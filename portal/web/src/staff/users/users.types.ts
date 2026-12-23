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
export type NewUser = { name: string; email: string; billing: Billing; currency: string }
export type AddUserProps = {
  busy: boolean
  problem: string | null
  onSubmit: (user: NewUser) => void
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
export type UserSummaryProps = { user: UserDetails; onChange: (what: UserChange) => void }
export type EditUserProps = {
  user: UserDetails
  busy: boolean
  problem: string | null
  onSubmit: (values: { name: string; email: string }) => void
  onClose: () => void
}
