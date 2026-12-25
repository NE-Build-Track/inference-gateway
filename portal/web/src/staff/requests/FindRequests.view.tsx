import { Link } from 'react-router'
import { Field } from '../../shared/ui/Field.view.tsx'
import { Form } from '../../shared/ui/Form.view.tsx'
import { Select } from '../../shared/ui/Select.view.tsx'
import type { FindRequestsProps } from './requests.types.ts'

const DAYS = [
  { value: '1', label: 'Last 24 hours' },
  { value: '7', label: 'Last 7 days' },
  { value: '31', label: 'Last 31 days' },
]
const OUTCOMES = [
  { value: '', label: 'Any' },
  { value: 'succeeded', label: 'Succeeded' },
  { value: 'failed', label: 'Failed' },
  { value: 'disconnected', label: 'Customer left' },
  { value: 'interrupted', label: 'Gateway stopped' },
  { value: 'running', label: 'Running' },
]

export function FindRequests({ filter, models, user, onFilter, onOpen }: FindRequestsProps) {
  const any = { value: '', label: 'Any' }
  return (
    <search className="find">
      <Form
        // A new address in the browser fills the fields again.
        key={JSON.stringify([filter, models])}
        fields={['days', 'model', 'outcome', 'request']}
        submit="Find"
        busy={false}
        problem={null}
        onSubmit={({ request, ...chosen }) =>
          request ? onOpen(request) : onFilter({ ...chosen, user: filter.user })
        }
      >
        <Select label="When" name="days" value={filter.days} options={DAYS} />
        <Select
          label="Model"
          name="model"
          value={filter.model}
          options={[any, ...models.map((model) => ({ value: model, label: model }))]}
        />
        <Select label="Outcome" name="outcome" value={filter.outcome} options={OUTCOMES} />
        <Field label="Or a request's ID" name="request" type="search" maxLength={200} />
      </Form>
      {user !== null && (
        <p>
          Only requests of <bdi>{user}</bdi>. <Link to="/requests">Show everybody's</Link>
        </p>
      )}
    </search>
  )
}
