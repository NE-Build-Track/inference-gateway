import { Link } from 'react-router'
import { Warning } from '../../shared/ui/Warning.view.tsx'

/** Said on the first page, so that nobody has to go and look. */
export function AllowanceNotice({ message }: { message: string }) {
  return (
    <Warning message={message}>
      <Link to="/network">See the allowance</Link>
    </Warning>
  )
}
