import { Confirm } from '../../shared/ui/Confirm.view.tsx'

export type ConfirmRetireProps = {
  model: string
  busy: boolean
  problem: string | null
  onConfirm: () => void
  onClose: () => void
}

export function ConfirmRetire({ model, ...rest }: ConfirmRetireProps) {
  return (
    <Confirm title={`Stop selling ${model}?`} action="Stop selling" danger {...rest}>
      <p>
        New requests for this model are refused until you set another price. Running requests finish
        and are charged.
      </p>
    </Confirm>
  )
}
