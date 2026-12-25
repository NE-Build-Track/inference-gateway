import { Field } from '../../shared/ui/Field.view.tsx'
import { Form } from '../../shared/ui/Form.view.tsx'
import type { FindUsersProps } from './users.types.ts'

export function FindUsers({ search, onSearch }: FindUsersProps) {
  return (
    <search className="find">
      <Form
        // A new address in the browser fills the fields again.
        key={`${search.text} ${search.below}`}
        fields={['text', 'below']}
        submit="Find"
        busy={false}
        problem={null}
        onSubmit={onSearch}
      >
        <Field
          label="Name, email address or ID"
          name="text"
          type="search"
          maxLength={254}
          defaultValue={search.text}
        />
        <Field
          label="Balance below"
          name="below"
          inputMode="decimal"
          pattern="\d{1,9}(\.\d{1,9})?"
          title="An amount such as 5 or 2.50"
          defaultValue={search.below}
        />
      </Form>
    </search>
  )
}
