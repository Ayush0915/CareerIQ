/**
 * The two pieces of Markdown the coaching models actually emit: **bold** and
 * `code`. They were shown as literal asterisks and backticks. Rendered as React
 * nodes, never as HTML, so model output cannot inject markup.
 */
import type { ReactNode } from 'react'

const TOKEN = /(\*\*[^*\n]+\*\*|`[^`\n]+`)/g

export function renderInlineMarkdown(text: string): ReactNode[] {
  return text.split(TOKEN).map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={i} style={{ color: '#1A1D2E' }}>{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code key={i} style={{ fontFamily: 'ui-monospace, Menlo, monospace', fontSize: '0.9em', background: '#F3F4F6', padding: '1px 5px', borderRadius: 4 }}>
          {part.slice(1, -1)}
        </code>
      )
    }
    return part
  })
}

/** The same text without the markers, for pasting into a resume. */
export function stripInlineMarkdown(text: string): string {
  return text.replace(/\*\*([^*\n]+)\*\*/g, '$1').replace(/`([^`\n]+)`/g, '$1')
}
