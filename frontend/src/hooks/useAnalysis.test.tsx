import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { analyzeResumeStream } from '../services/api'
import type { AnalysisResponse } from '../types/api'
import { useAnalysis } from './useAnalysis'

vi.mock('../services/api', () => ({ analyzeResumeStream: vi.fn() }))

const stream = vi.mocked(analyzeResumeStream)
const file = new File(['x'], 'cv.pdf')

describe('useAnalysis', () => {
  beforeEach(() => localStorage.clear())

  it('reports a connection that closes without a result', async () => {
    stream.mockReturnValue({ done: Promise.resolve(), abort: vi.fn() })
    const { result } = renderHook(() => useAnalysis())
    await act(() => result.current.run(file, 'jd'))
    expect(result.current.error).toMatch(/connection was lost/)
    expect(result.current.loading).toBe(false)
  })

  it('shows no error when the analysis completes', async () => {
    stream.mockImplementation((_f, _j, _jf, handlers) => {
      handlers?.onComplete?.({ semantic_match_score: 50 } as AnalysisResponse)
      return { done: Promise.resolve(), abort: vi.fn() }
    })
    const { result } = renderHook(() => useAnalysis())
    await act(() => result.current.run(file, 'jd'))
    expect(result.current.error).toBeNull()
    expect(result.current.data?.semantic_match_score).toBe(50)
  })

  it('stays quiet when the user cancels', async () => {
    let finish: () => void = () => {}
    const done = new Promise<void>((resolve) => { finish = resolve })
    stream.mockReturnValue({ done, abort: () => finish() })
    const { result } = renderHook(() => useAnalysis())
    let running: Promise<void> = Promise.resolve()
    act(() => { running = result.current.run(file, 'jd') })
    await act(async () => { result.current.reset(); await running })
    expect(result.current.error).toBeNull()
    expect(result.current.loading).toBe(false)
  })
})
