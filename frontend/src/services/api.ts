import type {
  AnalysisResponse,
  AnalysisStreamEvent,
  CoachingMode,
  CoachingPayload,
  CoachingResponse,
} from '../types/api'

interface StreamHandlers {
  onProgress?: (progress: number, message: string) => void
  onComplete?: (result: AnalysisResponse) => void
  onError?: (message: string) => void
}

interface RequestOptions {
  signal?: AbortSignal
}

interface JsonRequestOptions {
  method?: 'GET' | 'POST'
  body?: unknown
  timeoutMs?: number
  signal?: AbortSignal
}

/**
 * Minimal JSON fetch wrapper.
 *
 * Replaces axios, which was pulled in for five calls and gave us three things
 * over fetch: a timeout, JSON serialisation, and throwing on a non-2xx status.
 * All three are a dozen lines. An external abort signal is chained onto the
 * timeout controller so a caller can still cancel early.
 */
async function requestJson<T>(url: string, options: JsonRequestOptions = {}): Promise<T> {
  const { method = 'GET', body, timeoutMs = 30000, signal } = options
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  const forwardAbort = () => controller.abort()
  signal?.addEventListener('abort', forwardAbort)

  try {
    const response = await fetch(url, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    })
    if (!response.ok) {
      throw new Error(`${method} ${url} failed with status ${response.status}`)
    }
    return (await response.json()) as T
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', forwardAbort)
  }
}

const BASE_URL = import.meta.env.VITE_API_URL || '/api/v1'

// /health sits at the server root, not under the versioned API prefix.
const HEALTH_URL = `${BASE_URL.replace(/\/api\/v\d+\/?$/, '')}/health`

let wakeInFlight: Promise<boolean> | null = null

/**
 * Nudges the backend awake and resolves when it answers.
 *
 * Render's free tier stops the instance after 15 minutes idle and takes about
 * a minute to come back, model load included. Every request timeout in this
 * file is 45-65s, so the first analysis after a quiet period was guaranteed to
 * abort before the server finished booting — and the user saw a timeout rather
 * than a cold start.
 *
 * Calling this on mount spends that minute while the user is still choosing a
 * file and pasting a job description, which is already the slowest part of the
 * flow for them.
 *
 * Deliberately never rejects: a failed wake-up is not a failed analysis, and
 * the real request will surface a genuine outage on its own. Concurrent callers
 * share one in-flight request.
 */
export function wakeBackend(timeoutMs = 90000): Promise<boolean> {
  if (wakeInFlight) return wakeInFlight

  wakeInFlight = requestJson<unknown>(HEALTH_URL, { timeoutMs })
    .then(() => true)
    .catch(() => false)
    .finally(() => {
      // Allow a later retry once this attempt settles — an instance can spin
      // down again during a long session.
      setTimeout(() => {
        wakeInFlight = null
      }, 60000)
    })

  return wakeInFlight
}

function buildAnalysisForm(
  file: File,
  jobDescription: string | File | null,
  jobDescriptionFile: File | null,
): FormData {
  const formData = new FormData()
  formData.append('file', file)

  if (jobDescriptionFile instanceof File) {
    formData.append('job_description_file', jobDescriptionFile)
  } else if (jobDescription instanceof File) {
    formData.append('job_description_file', jobDescription)
  } else if (jobDescription) {
    formData.append('job_description', jobDescription)
  }

  return formData
}

/**
 * Streams the analysis, emitting progress events until the result arrives.
 *
 * Returns an `abort` function. Without one, navigating away mid-analysis left
 * the stream running against state nobody was listening to.
 */
export function analyzeResumeStream(
  file: File,
  jobDescription: string | File | null,
  jobDescriptionFile: File | null = null,
  { onProgress, onComplete, onError }: StreamHandlers = {},
): { done: Promise<void>; abort: () => void } {
  const controller = new AbortController()

  const done = (async () => {
    let response: Response
    try {
      response = await fetch(`${BASE_URL}/analyze`, {
        method: 'POST',
        body: buildAnalysisForm(file, jobDescription, jobDescriptionFile),
        signal: controller.signal,
      })
    } catch (err) {
      if ((err as Error).name === 'AbortError') return
      throw new Error('Could not reach the server. Is the backend running?')
    }

    if (!response.ok) {
      let detail = 'Analysis failed. Please try again.'
      try {
        const body = await response.json()
        detail = body.detail || detail
      } catch {
        /* non-JSON error body — keep the default message */
      }
      throw new Error(detail)
    }

    const reader = response.body!.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    const emit = (part: string) => {
      const trimmed = part.trim()
      if (!trimmed.startsWith('data: ')) return

      let payload: AnalysisStreamEvent
      try {
        payload = JSON.parse(trimmed.slice(6)) as AnalysisStreamEvent
      } catch (err) {
        // One malformed frame must not cost the report that follows it.
        console.error('Malformed SSE payload', err)
        return
      }

      if (payload.event === 'progress') onProgress?.(payload.progress, payload.message)
      else if (payload.event === 'complete') onComplete?.(payload.result)
      else if (payload.event === 'error') onError?.(payload.message)
    }

    try {
      for (;;) {
        const { done: finished, value } = await reader.read()
        if (finished) {
          // A last frame that arrived without its trailing blank line would
          // otherwise sit in the buffer and be discarded — losing the entire
          // report after the server had already done the work. JSON.parse
          // rejects a truncated frame, so a genuinely incomplete tail is still
          // dropped rather than half-read.
          if (buffer.trim()) emit(buffer)
          break
        }

        buffer += decoder.decode(value, { stream: true })
        const parts = buffer.split('\n\n')
        buffer = parts.pop() ?? ''

        for (const part of parts) emit(part)
      }
    } catch (err) {
      if ((err as Error).name !== 'AbortError') throw err
    } finally {
      reader.cancel().catch(() => {})
    }
  })()

  return { done, abort: () => controller.abort() }
}

/**
 * Generates one coaching artefact.
 *
 * One call per mode, on demand. The previous bundle endpoint fired all five
 * generators on every visit to the tab — five of roughly twenty free requests
 * per minute, for output the user might never scroll to.
 */
export async function generateCoaching(
  mode: CoachingMode,
  payload: CoachingPayload,
  { signal }: RequestOptions = {},
): Promise<CoachingResponse> {
  return requestJson<CoachingResponse>(`${BASE_URL}/ai-coach/generate`, {
    method: 'POST',
    body: { mode, ...payload },
    // Two AI attempts (and, for bullets, a fabrication re-check) before the
    // server falls back to its rule-based answer.
    timeoutMs: 120000,
    signal,
  })
}

export async function getCoachingModes(): Promise<Array<{ id: CoachingMode; label: string }>> {
  const data = await requestJson<{ modes: Array<{ id: CoachingMode; label: string }> }>(
    `${BASE_URL}/ai-coach/modes`,
    { timeoutMs: 10000 },
  )
  return data.modes
}

