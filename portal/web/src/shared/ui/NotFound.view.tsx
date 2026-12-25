import { Link } from 'react-router'
import { Title } from './Title.view.tsx'

export function NotFound() {
  return (
    <>
      <Title>There is no such page</Title>
      <h1>There is no such page</h1>
      <p>
        <Link to="/">Go to the first page</Link>
      </p>
    </>
  )
}
