import { Facts } from '../../../shared/ui/Facts.view.tsx'
import { Share } from '../../../shared/ui/Share.view.tsx'
import { Table } from '../../../shared/ui/Table.view.tsx'
import type { CheckedProps, ContinuedProps, FiguresProps, LikenessProps } from './texts.types.ts'

/** A text that the model went on with. */
export function Continued({ start, text }: ContinuedProps) {
  return (
    <p className="kept">
      {start}
      <mark>{text}</mark>
    </p>
  )
}

const PAIRS = [{ name: 'Text' }, { name: 'Other text' }, { name: 'How alike' }]

export function Likeness({ size, pairs }: LikenessProps) {
  return (
    <>
      <p>Each text became {size} numbers.</p>
      <Table
        caption="Each two texts, the most alike first"
        columns={PAIRS}
        empty="Give two texts or more to see how alike they are."
      >
        {pairs.map((pair) => (
          <tr key={pair.key}>
            <td>{pair.one}</td>
            <td>{pair.other}</td>
            <td>
              <Share share={pair.share} />
            </td>
          </tr>
        ))}
      </Table>
    </>
  )
}

const CATEGORIES = [{ name: 'Category' }, { name: 'Found' }, { name: 'How likely' }]

export function Checked({ verdict, categories }: CheckedProps) {
  return (
    <>
      <p className="verdict">{verdict}</p>
      <Table
        caption="Each category, the likeliest first"
        columns={CATEGORIES}
        empty="The model named no categories."
      >
        {categories.map((category) => (
          <tr key={category.name}>
            <th scope="row">{category.name}</th>
            <td>{category.flagged ? <strong className="tag">Yes</strong> : 'No'}</td>
            <td>
              <Share share={category.share} />
            </td>
          </tr>
        ))}
      </Table>
    </>
  )
}

export function Figures({ figures }: FiguresProps) {
  return <Facts big facts={figures} />
}
