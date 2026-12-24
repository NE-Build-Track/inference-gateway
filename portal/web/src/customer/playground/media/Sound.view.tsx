export type SoundProps = { src: string; file: string }

export function Sound({ src, file }: SoundProps) {
  return (
    <>
      {/* biome-ignore lint/a11y/useMediaCaption: the words are in the box above it. */}
      <audio controls src={src} aria-label="The text, read aloud" />
      <a href={src} download={file}>
        Download {file}
      </a>
    </>
  )
}
