import brand from '../../../../brand/brand.json'

/** The browser tab's name for a page, or only the brand's while there is no page yet. */
export function Title({ children }: { children?: string }) {
  return <title>{children ? `${children} · ${brand.name}` : brand.name}</title>
}
