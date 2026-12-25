import { Link } from 'react-router'
import { Facts } from '../../shared/ui/Facts.view.tsx'
import { Title } from '../../shared/ui/Title.view.tsx'
import type { UserSummaryProps } from './users.types.ts'

export function UserSummary({ user, sent, onChange, onInvite }: UserSummaryProps) {
  return (
    <>
      <Title>{user.name}</Title>
      <p>
        <Link to="/users">All users</Link>
      </p>
      <div className="page-head">
        <h1>
          <bdi>{user.name}</bdi>
        </h1>
        {user.disabled && <span className="tag">Disabled</span>}
      </div>
      <Facts
        facts={[
          { name: 'Email address', value: user.email ?? 'None' },
          { name: 'Billing', value: user.billing === 'prepaid' ? 'Prepaid' : 'Unlimited' },
          { name: 'ID', value: user.id },
        ]}
      />
      <p>
        <Link to={`/requests?user=${encodeURIComponent(user.id)}`}>Their requests</Link>
      </p>
      <div className="actions start">
        <button type="button" className="second" onClick={() => onChange('details')}>
          Change name or address
        </button>
        <button type="button" className="second" onClick={() => onChange('billing')}>
          {user.billing === 'prepaid' ? 'Make unlimited' : 'Make prepaid'}
        </button>
        <button type="button" className="second" onClick={() => onChange('access')}>
          {user.disabled ? 'Enable' : 'Disable'}
        </button>
        {user.email && !user.disabled && (
          <button type="button" className="second" onClick={onInvite}>
            Send an invitation
          </button>
        )}
      </div>
      <p role="status">{sent}</p>
    </>
  )
}
