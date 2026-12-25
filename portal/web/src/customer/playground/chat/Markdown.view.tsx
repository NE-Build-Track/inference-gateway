import type { ComponentProps } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/** The page has headings of its own above these. */
const PARTS = {
  h1: 'h3',
  h2: 'h4',
  h3: 'h5',
  h4: 'h6',
  h5: 'h6',
  a: ({ href, children }: ComponentProps<'a'>) => (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  ),
  pre: ({ children }: ComponentProps<'pre'>) => (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: without it, Safari can't scroll by keyboard.
    <pre tabIndex={0}>{children}</pre>
  ),
} as const

const PLUGINS = [remarkGfm]
/** A picture's address could carry the conversation to somebody else. */
const NEVER = ['img']

/** A model's answer. Markdown can't bring in scripts, styles or pictures. */
export function Markdown({ text }: { text: string }) {
  return (
    <div className="markdown">
      <ReactMarkdown remarkPlugins={PLUGINS} components={PARTS} disallowedElements={NEVER}>
        {text}
      </ReactMarkdown>
    </div>
  )
}
