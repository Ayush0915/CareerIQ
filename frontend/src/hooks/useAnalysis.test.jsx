import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { analyzeResumeStream } from '../services/api'
import { useAnalysis } from './useAnalysis'

vi.mock('../services/api', () => ({ analyzeResumeStream: vi.fn() }))

const file = new File(['x'], 'cv.pdf')

describe('useAnalysis', () => {
  beforeEach(() => localStorage.clear())

  it('reports a connection that closes without a result', async () => {
    analyzeResumeStream.mockReturnValue({ done: Promise.resolve(), abort: vi.fn() })
    const { result } = renderHook(() => useAnalysis())
    await act(() => result.current.run(file, 'jd'))
    expect(result.current.error).toMatch(/connection was lost/)
    expect(result.current.loading).toBe(false)
  })

  it('shows no error when the analysis completes', async () => {
    analyzeResumeStream.mockImplementation((_f, _j, _jf, { onComplete }) => {
      onComplete({ semantic_match_score: 50 })
      return { done: Promise.resolve(), abort: vi.fn() }
    })
    const { result } = renderHook(() => useAnalysis())
    await act(() => result.current.run(file, 'jd'))
    expect(result.current.error).toBeNull()
    expect(result.current.data.semantic_match_score).toBe(50)
  })

  it('stays quiet when the user cancels', async () => {
    let finish
    const done = new Promise((resolve) => { finish = resolve })
    analyzeResumeStream.mockReturnValue({ done, abort: () => finish() })
    const { result } = renderHook(() => useAnalysis())
    let running
    act(() => { running = result.current.run(file, 'jd') })
    await act(async () => { result.current.reset(); await running })
    expect(result.current.error).toBeNull()
    expect(result.current.loading).toBe(false)
  })
})
