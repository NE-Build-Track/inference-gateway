import type { PanelProps } from '../playground.types.ts'
import { Trial } from '../run/Trial.tsx'
import { TextForm } from './TextForm.view.tsx'
import type { TextTool } from './texts.types.ts'

export type TextPanelProps<Request extends object, Found> = PanelProps & {
  of: TextTool<Request, Found>
}

/** Tries an endpoint that takes a text. */
export function TextPanel<Request extends object, Found>(props: TextPanelProps<Request, Found>) {
  return <Trial {...props} form={(state) => <TextForm {...props.of.form} {...state} />} />
}
