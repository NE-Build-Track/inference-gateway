import { Field } from '../../../shared/ui/Field.view.tsx'
import { Form } from '../../../shared/ui/Form.view.tsx'
import { Table } from '../../../shared/ui/Table.view.tsx'
import type { ModelFormProps, ModelTableProps } from './models.types.ts'

const COLUMNS = [{ name: 'Name' }, { name: 'About' }, { name: 'Released' }]

export function ModelForm({ one, busy, problem, onSubmit }: ModelFormProps) {
  return (
    <Form fields={['model']} submit="Ask" busy={busy} problem={problem} onSubmit={onSubmit}>
      {one ? (
        <Field
          label="One model's name"
          name="model"
          optional
          hint="Leave it empty to see them all"
        />
      ) : (
        <p>There is nothing to fill in.</p>
      )}
    </Form>
  )
}

export function ModelTable({ models }: ModelTableProps) {
  return (
    <Table caption="Models" columns={COLUMNS} empty="No model can be used right now.">
      {models.map((model) => (
        <tr key={model.name}>
          <th scope="row">{model.name}</th>
          <td>{model.about}</td>
          <td>{model.released ?? 'Not known'}</td>
        </tr>
      ))}
    </Table>
  )
}
