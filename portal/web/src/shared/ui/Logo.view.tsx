import brand from '../../../../brand/brand.json'
import light from '../../../../brand/logo.svg'
import dark from '../../../../brand/logo-dark.svg'

export function Logo() {
  return (
    <span className="logo">
      <picture>
        <source srcSet={dark} media="(prefers-color-scheme: dark)" />
        <img src={light} alt="" width="32" height="32" />
      </picture>
      {brand.name}
    </span>
  )
}
