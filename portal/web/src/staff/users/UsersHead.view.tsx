import { Title } from '../../shared/ui/Title.view.tsx'

export function UsersHead({ onAdd }: { onAdd: () => void }) {
  return (
    <div className="page-head">
      <Title>Users</Title>
      <h1>Users</h1>
      <button type="button" onClick={onAdd}>
        Add a user
      </button>
    </div>
  )
}
