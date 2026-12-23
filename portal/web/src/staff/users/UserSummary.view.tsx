import { Link } from 'react-router'
import { Title } from '../../shared/ui/Title.view.tsx'
import type { UserSummaryProps } from './users.types.ts'

export function UserSummary({ user, onChange }: UserSummaryProps) {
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
      <dl className="facts">
        <div>
          <dt>Email address</dt>
          <dd>{user.email ?? 'None'}</dd>
        </div>
        <div>
          <dt>Billing</dt>
          <dd>{user.billing === 'prepaid' ? 'Prepaid' : 'Unlimited'}</dd>
        </div>
        <div>
          <dt>ID</dt>
          <dd translate="no">{user.id}</dd>
        </div>
      </dl>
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
      </div>
    </>
  )
}
