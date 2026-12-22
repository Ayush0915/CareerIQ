import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { renderInlineMarkdown, stripInlineMarkdown } from './inlineMarkdown'

describe('inline markdown', () => {
  it('renders bold and code without the markers', () => {
    const { container } = render(<p>{renderInlineMarkdown('**Week 1 — K8s**\nRun `kubectl run` daily')}</p>)
    expect(screen.getByText('Week 1 — K8s').tagName).toBe('STRONG')
    expect(screen.getByText('kubectl run').tagName).toBe('CODE')
    expect(container.textContent).not.toMatch(/\*\*|`/)
  })

  it('does not turn model output into HTML', () => {
    const { container } = render(<p>{renderInlineMarkdown('**<img src=x onerror=alert(1)>**')}</p>)
    expect(container.querySelector('img')).toBeNull()
  })

  it('leaves lone asterisks and plain text alone', () => {
    expect(stripInlineMarkdown('5 * 3 = 15, **Key change:** done')).toBe('5 * 3 = 15, Key change: done')
  })
})
