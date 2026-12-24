import type { PanelProps } from '../playground.types.ts'
import { Trial } from '../run/Trial.tsx'
import type { RecordingTool } from './media.types.ts'
import { RecordingForm } from './RecordingForm.view.tsx'

/** Tries an endpoint that writes down what a recording says. */
export function RecordingPanel<Request extends object>(
  props: PanelProps & { of: RecordingTool<Request> },
) {
  return <Trial {...props} form={(state) => <RecordingForm {...props.of.form} {...state} />} />
}
