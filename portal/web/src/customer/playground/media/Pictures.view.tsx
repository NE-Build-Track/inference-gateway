import type { PicturesProps } from './media.types.ts'

export function Pictures({ pictures }: PicturesProps) {
  if (pictures.length === 0) return <p className="empty">The model sent no picture.</p>
  return (
    <ul className="pictures">
      {pictures.map(({ src, alt, file }) => (
        <li key={file}>
          <img src={src} alt={alt} />
          <a href={src} download={file}>
            Download {file}
          </a>
        </li>
      ))}
    </ul>
  )
}
