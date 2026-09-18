import { useState } from 'react'
import {
  ShieldCheck, ShieldAlert, ShieldX,
  User, List, Search, Calendar, GraduationCap,
  LayoutTemplate, AlignLeft, TrendingUp, ChevronDown, ChevronUp
} from 'lucide-react'
import Card from './ui/Card'
import Badge from './ui/Badge'
import ScoreBar from './ui/ScoreBar'

import type { LucideIcon } from 'lucide-react'
import type { ATSCheck, ATSSimulation } from '../types/api'


// Weights mirror services/ats_simulator.py. Keyword density (25%) was removed:
// it measured JD word overlap, which ATS Keyword Coverage already reports. Its
// weight was shared across these seven in proportion to what each already had.
const CHECK_META: Record<string, { label: string; icon: LucideIcon; weight: string }> = {
  contact_info:        { label:'Contact Info',          icon:User,           weight:'11%' },
  section_headers:     { label:'Section Headers',       icon:List,           weight:'16%' },
  date_consistency:    { label:'Date Consistency',      icon:Calendar,       weight:'11%' },
  education:           { label:'Education',             icon:GraduationCap,  weight:'9%'  },
  format_parseability: { label:'Format & Parseability', icon:LayoutTemplate, weight:'20%' },
  length:              { label:'Resume Length',         icon:AlignLeft,      weight:'13%' },
  quantification:      { label:'Quantified Impact',     icon:TrendingUp,     weight:'20%' },
}

function statusFromScore(score: number) {
  if (score >= 75) return 'pass'
  if (score >= 45) return 'warn'
  return 'fail'
}

interface StatusStyle {
  color: string
  bg: string
  border: string
  barColor: string
}

const STATUS_STYLE: Record<string, StatusStyle> = {
  pass: { color:'#16A34A', bg:'#F0FDF4', border:'#BBF7D0', barColor:'#22C55E' },
  warn: { color:'#D97706', bg:'#FFFBEB', border:'#FDE68A', barColor:'#F59E0B' },
  fail: { color:'#DC2626', bg:'#FEF2F2', border:'#FECACA', barColor:'#EF4444' },
}

interface VerdictStyle {
  color: string
  bg: string
  border: string
  barColor?: string
  icon: LucideIcon
}

const VERDICT_STYLE: Record<string, VerdictStyle> = {
  'ATS-Ready':        { color:'#16A34A', bg:'#F0FDF4', border:'#BBF7D0', icon:ShieldCheck },
  'Needs Improvement':{ color:'#D97706', bg:'#FFFBEB', border:'#FDE68A', icon:ShieldAlert },
  'High ATS Risk':    { color:'#DC2626', bg:'#FEF2F2', border:'#FECACA', icon:ShieldX     },
}

function CheckRow({ checkKey, data }: { checkKey: string; data: ATSCheck }) {
  const [open, setOpen] = useState(false)
  const meta   = CHECK_META[checkKey] ?? { label: checkKey, icon: Search, weight: '—' }
  const Icon   = meta.icon
  const status = statusFromScore(data.score)
  // noUncheckedIndexedAccess: statusFromScore only ever returns these three,
  // but the compiler cannot know that, and a fallback is cheaper than an assertion.
  const ss     = STATUS_STYLE[status] ?? STATUS_STYLE.fail!

  // Build extra detail items from check-specific fields
  const details: string[] = []
  if (data.found?.length)           details.push(`Found: ${data.found.join(', ')}`)
  if (data.missing?.length)         details.push(`Missing: ${data.missing.join(', ')}`)
  if (data.headers_found?.length)   details.push(`Headers: ${data.headers_found.join(', ')}`)
  if (data.critical_missing?.length)details.push(`Critical missing: ${data.critical_missing.join(', ')}`)
  if (data.matched_count != null)   details.push(`${data.matched_count} of ${data.jd_total_keywords} JD keywords matched`)
  if (data.top_missing?.length)     details.push(`Top missing keywords: ${data.top_missing.slice(0,6).join(', ')}`)
  if (data.gap_detected)            details.push('Possible employment gap detected')
  if (data.degrees_found?.length)   details.push(`Degrees: ${data.degrees_found.join(', ')}`)
  if (data.word_count != null)      details.push(`~${data.word_count} words (~${data.estimated_pages} pages)`)
  if (data.issues?.length)          data.issues.forEach((i: string) => details.push(i))
  if (data.bullet_lines != null)    details.push(`${data.bullet_lines} bullet-point lines found`)
  if (data.count != null)           details.push(`${data.count} quantified achievement(s) detected`)
  if (data.samples?.length)         details.push(`Examples: ${data.samples.slice(0,3).join(' · ')}`)

  return (
    <div style={{ borderBottom:'1px solid #F0F1F5', overflow:'hidden' }}>
      <button
        onClick={() => setOpen(!open)}
        style={{ width:'100%', display:'flex', alignItems:'center', gap:12, padding:'13px 18px', background:'none', border:'none', cursor:'pointer', textAlign:'left' }}
        onMouseEnter={e => e.currentTarget.style.background='#FAFBFF'}
        onMouseLeave={e => e.currentTarget.style.background='none'}
      >
        {/* Icon */}
        <div style={{ width:30, height:30, borderRadius:8, background:ss.bg, border:`1px solid ${ss.border}`, display:'flex', alignItems:'center', justifyContent:'center', flexShrink:0 }}>
          <Icon size={13} color={ss.color} />
        </div>

        {/* Label + bar */}
        <div style={{ flex:1, minWidth:0 }}>
          <ScoreBar
            label={meta.label}
            value={data.score}
            color={ss.barColor}
            height={5}
            className="mb-0"
          />
        </div>

        {/* Chevron */}
        {open ? <ChevronUp size={13} color="#9CA3AF" style={{ flexShrink:0 }} />
               : <ChevronDown size={13} color="#9CA3AF" style={{ flexShrink:0 }} />}
      </button>

      {open && (
        <div style={{ padding:'0 18px 14px 60px' }} className="animate-fade-in">
          <p style={{ fontSize:'0.78rem', color:'#6B7280', marginBottom: (details.length || data.evidence?.examples?.length) ? 8 : 0, lineHeight:1.55 }}>{data.note}</p>
          
          {(data.evidence?.examples?.length ?? 0) > 0 && (
            <div style={{ background:'#F8FAFC', border:'1px solid #E2E8F0', borderRadius:8, padding:'8px 12px', marginBottom:8 }}>
              <span style={{ fontSize:'0.65rem', fontWeight:700, color:'#64748B', textTransform:'uppercase', letterSpacing:'0.05em', display:'block', marginBottom:4 }}>
                Evidence & Concrete Examples
              </span>
              <ul style={{ margin:0, padding:0, listStyle:'none', display:'flex', flexDirection:'column', gap:4 }}>
                {(data.evidence?.examples ?? []).map((ex: string, idx: number) => (
                  <li key={idx} style={{ fontSize:'0.72rem', color:'#334155', fontFamily:'monospace', background:'#FFFFFF', padding:'3px 8px', borderRadius:4, border:'1px solid #E2E8F0' }}>
                    {ex}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {details.length > 0 && (
            <ul style={{ margin:0, padding:0, listStyle:'none', display:'flex', flexDirection:'column', gap:4 }}>
              {details.map((d, i) => (
                <li key={i} style={{ fontSize:'0.72rem', color:'#9CA3AF', display:'flex', gap:6, alignItems:'flex-start' }}>
                  <span style={{ color: ss.barColor, marginTop:1 }}>›</span> {d}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}

export default function ATSBreakdown({ atsData }: { atsData?: ATSSimulation | null }) {
  if (!atsData) return (
    <Card padding={40} className="text-center">
      <ShieldAlert size={32} color="#E8EAF0" style={{ margin:'0 auto 12px', display:'block' }} />
      <p style={{ color:'#9CA3AF', fontSize:'0.875rem' }}>ATS simulation data not available.</p>
    </Card>
  )

  const { overall_ats_score, checks, top_issues, verdict } = atsData
  const vs = VERDICT_STYLE[verdict] ?? VERDICT_STYLE['High ATS Risk']!
  const VIcon = vs.icon

  const passCount = Object.values(checks).filter(c => c.score >= 75).length
  const warnCount = Object.values(checks).filter(c => c.score >= 45 && c.score < 75).length
  const failCount = Object.values(checks).filter(c => c.score < 45).length

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16 }}>

      {/* Hero score card */}
      <Card padding={22}>
        <div style={{ display:'flex', alignItems:'center', gap:20 }}>
          {/* Big score */}
          <div style={{ textAlign:'center', flexShrink:0 }}>
            <div style={{
              width:88, height:88, borderRadius:'50%',
              background:`conic-gradient(${vs.barColor || '#22C55E'} ${overall_ats_score * 3.6}deg, #F0F1F5 0deg)`,
              display:'flex', alignItems:'center', justifyContent:'center',
            }}>
              <div style={{ width:68, height:68, borderRadius:'50%', background:'#fff', display:'flex', flexDirection:'column', alignItems:'center', justifyContent:'center' }}>
                <span style={{ fontSize:'1.5rem', fontWeight:800, color:vs.color, lineHeight:1 }}>{Math.round(overall_ats_score)}</span>
                <span style={{ fontSize:'0.6rem', color:'#9CA3AF', marginTop:1 }}>/ 100</span>
              </div>
            </div>
          </div>

          {/* Verdict + stats */}
          <div style={{ flex:1 }}>
            <div style={{ display:'flex', alignItems:'center', gap:8, marginBottom:8 }}>
              <VIcon size={16} color={vs.color} />
              <span style={{ fontWeight:700, fontSize:'1rem', color:'#1A1D2E' }}>ATS Simulation</span>
              <Badge bg={vs.bg} border={vs.border} color={vs.color} style={{ fontSize:'0.72rem', fontWeight:700 }}>
                {verdict}
              </Badge>
            </div>

            <div style={{ display:'flex', gap:16, marginBottom:12 }}>
              <span style={{ fontSize:'0.75rem', color:'#16A34A', fontWeight:600 }}>✓ {passCount} passed</span>
              <span style={{ fontSize:'0.75rem', color:'#D97706', fontWeight:600 }}>⚠ {warnCount} warnings</span>
              <span style={{ fontSize:'0.75rem', color:'#DC2626', fontWeight:600 }}>✗ {failCount} failed</span>
            </div>

            <ScoreBar value={overall_ats_score} gradient={`linear-gradient(90deg, ${vs.color}, ${vs.barColor || vs.color})`} showPercent={false} className="mb-0" />
          </div>
        </div>

        {/* Top issues strip */}
        {top_issues.length > 0 && (
          <div style={{ marginTop:16, padding:'12px 14px', background:'#FFFBEB', border:'1px solid #FDE68A', borderRadius:10 }}>
            <p style={{ fontSize:'0.7rem', fontWeight:700, color:'#D97706', textTransform:'uppercase', letterSpacing:'0.06em', marginBottom:6 }}>Top Issues to Fix</p>
            <ul style={{ margin:0, padding:0, listStyle:'none', display:'flex', flexDirection:'column', gap:4 }}>
              {top_issues.map((issue, i) => (
                <li key={i} style={{ fontSize:'0.78rem', color:'#92400E', display:'flex', gap:6 }}>
                  <span style={{ color:'#F59E0B' }}>•</span> {issue}
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      {/* 8 Check rows */}
      <Card padding={0} style={{ overflow:'hidden' }}>
        <div style={{ padding:'14px 18px', borderBottom:'1px solid #F0F1F5', display:'flex', alignItems:'center', justifyContent:'space-between' }}>
          <span style={{ fontWeight:700, fontSize:'0.875rem', color:'#1A1D2E' }}>8-Point ATS Checklist</span>
          <span style={{ fontSize:'0.68rem', color:'#9CA3AF' }}>Click any row to expand</span>
        </div>
        {Object.entries(checks).map(([key, data]) => (
          <CheckRow key={key} checkKey={key} data={data} />
        ))}
      </Card>
    </div>
  )
}
