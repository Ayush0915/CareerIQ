/**
 * Why the AI sections are missing, when they are.
 *
 * They were optional from the start, and when the model could not be reached
 * the report simply rendered without them — an empty space that looked
 * identical whether the key was unset, the daily allowance was spent, or the
 * provider had failed once. This component is the difference between a bug the
 * user reports and a state they understand.
 */
import { Clock, KeyRound, CloudOff } from 'lucide-react'
import Card from './ui/Card'
import type { LLMStatus } from '../types/api'

/** Name a model without the registry noise: "nvidia/x-120b-a12b:free" → "x-120b-a12b". */
export function modelLabel(id?: string | null): string {
  if (!id) return ''
  const parts = id.split('/')
  const last = parts[parts.length - 1] ?? id
  return last.replace(/:free$/, '')
}

const ICONS = {
  quota_exhausted: Clock,
  not_configured: KeyRound,
  failed: CloudOff,
} as const

interface Props {
  status?: LLMStatus | null
}

export default function LLMStatusNotice({ status }: Props) {
  // When the fallback filled the AI sections there is nothing missing to warn
  // about: the insights are shown as they are, with no banner.
  if (!status || status.available || status.fallback_used) return null

  const reason = (status.reason ?? 'failed') as keyof typeof ICONS
  const Icon = ICONS[reason] ?? CloudOff
  const message =
    status.message ||
    'AI analysis is unavailable. Everything else below is unaffected.'

  return (
    <Card padding={16} borderLeft="4px solid #F59E0B" role="status">
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
        <Icon size={18} color="#D97706" style={{ flexShrink: 0, marginTop: 1 }} />
        <div>
          <p style={{ fontWeight: 700, color: '#1A1D2E', fontSize: '0.875rem', margin: 0 }}>
            {status.fallback_used ? 'Showing rule-based insights' : 'AI analysis unavailable'}
          </p>
          <p style={{ fontSize: '0.82rem', color: '#4B5563', lineHeight: 1.6, margin: '4px 0 0' }}>
            {message}
          </p>
        </div>
      </div>
    </Card>
  )
}
