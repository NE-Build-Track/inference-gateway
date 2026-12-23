import type { CreditRecord, User } from '../../../api/generated/staff.ts'
import { money, plus } from '../../../shared/money/money.model.ts'
import { moment } from '../../../shared/time/time.model.ts'
import type { BalanceProps, CreditDraft, CreditPlan } from './credits.types.ts'

export function balanceOf(user: User, credits: readonly CreditRecord[]): BalanceProps {
  return {
    balance: money(user.balance, user.currency),
    held: money(user.held, user.currency),
    available: money(user.available, user.currency),
    credits: credits
      .toSorted((a, b) => b.created - a.created)
      .map(({ id, amount, currency, reason, created }) => ({
        id,
        amount: money(amount, currency),
        reason,
        at: moment(created),
      })),
  }
}

/** What a credit will do, to be read before it is confirmed. */
export function creditPlan(user: User, { amount, reason }: CreditDraft): CreditPlan {
  const takes = amount.startsWith('-')
  const size = money(amount.replace('-', ''), user.currency)
  return {
    title: takes ? `Take ${size} from ${user.name}?` : `Give ${user.name} ${size}?`,
    action: takes ? `Take ${size}` : `Give ${size}`,
    takes,
    before: money(user.balance, user.currency),
    after: money(plus(user.balance, amount), user.currency),
    reason,
  }
}

/** The one refusal that says something about an earlier try, and not about this one. */
export function creditProblem(error: { status?: number; message: string } | null): string | null {
  return error?.status === 409
    ? 'An earlier try went through after all. Close this, and look at the list before you try again'
    : (error?.message ?? null)
}
