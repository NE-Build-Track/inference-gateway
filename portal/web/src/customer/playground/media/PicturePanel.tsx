import type { PanelProps } from '../playground.types.ts'
import { Trial } from '../run/Trial.tsx'
import type { PictureTool } from './media.types.ts'
import { PictureForm } from './PictureForm.view.tsx'

/** Tries an endpoint that makes pictures. */
export function PicturePanel<Request extends object>(
  props: PanelProps & { of: PictureTool<Request> },
) {
  return <Trial {...props} form={(state) => <PictureForm {...props.of.form} {...state} />} />
}
