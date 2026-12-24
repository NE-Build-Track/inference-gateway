import { useEffect, useState } from 'react'
import { Sound } from './Sound.view.tsx'

/** Gives a sound an address for as long as it is on the page. */
export function Player({ sound, file }: { sound: Blob; file: string }) {
  const [src, setSrc] = useState<string>()
  useEffect(() => {
    const made = URL.createObjectURL(sound)
    setSrc(made)
    return () => URL.revokeObjectURL(made)
  }, [sound])
  return src ? <Sound src={src} file={file} /> : null
}
