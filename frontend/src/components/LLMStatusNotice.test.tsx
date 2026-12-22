/**
 * The notice that explains a missing AI section.
 *
 * The bug it exists for: three different causes — no key, a spent daily
 * allowance, a provider failure — all rendered as the same blank space, so a
 * user could not tell "come back after midnight" from "this is broken".
 */
import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import LLMStatusNotice, { modelLabel } from './LLMStatusNotice'

describe('LLMStatusNotice', () => {
  it('renders nothing when the AI sections are present', () => {
    const { container } = render(<LLMStatusNotice status={{ available: true }} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('renders nothing for a response that predates the field', () => {
    const { container } = render(<LLMStatusNotice status={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('tells the user when the allowance comes back', () => {
    render(
      <LLMStatusNotice
        status={{
          available: false,
          reason: 'quota_exhausted',
          retry_at: '2026-09-20T00:00+00:00',
          retry_after_s: 3600,
          message: "AI analysis is unavailable until 00:00 UTC — today's free-model allowance is spent.",
        }}
      />,
    )
    expect(screen.getByText(/unavailable until 00:00 UTC/)).toBeInTheDocument()
  })

  it('distinguishes an unconfigured key from a spent allowance', () => {
    render(
      <LLMStatusNotice
        status={{
          available: false,
          reason: 'not_configured',
          message: 'AI analysis is off — no model API key is configured.',
        }}
      />,
    )
    expect(screen.getByText(/no model API key/)).toBeInTheDocument()
  })

  it('says something rather than nothing when the reason is unknown', () => {
    render(<LLMStatusNotice status={{ available: false }} />)
    expect(screen.getByText(/Everything else below is unaffected/)).toBeInTheDocument()
  })

  it('is announced as a status, not left as decoration', () => {
    render(<LLMStatusNotice status={{ available: false, reason: 'failed', message: 'x' }} />)
    expect(screen.getByRole('status')).toBeInTheDocument()
  })
})

describe('modelLabel', () => {
  it('drops the vendor prefix and the free-tier suffix', () => {
    expect(modelLabel('nvidia/nemotron-3-super-120b-a12b:free')).toBe(
      'nemotron-3-super-120b-a12b',
    )
  })

  it('leaves a bare model id alone', () => {
    expect(modelLabel('some-model')).toBe('some-model')
  })

  it('is empty when the server named no model', () => {
    expect(modelLabel(undefined)).toBe('')
    expect(modelLabel(null)).toBe('')
  })
})

describe('LLMStatusNotice with rule-based insights', () => {
  it('says the insights are rule-based rather than missing', () => {
    render(<LLMStatusNotice status={{ available: false, reason: 'failed', fallback_used: true, message: 'rules' }} />)
    expect(screen.getByText('Showing rule-based insights')).toBeInTheDocument()
  })
})
