import { useState } from 'react'

import { CheckCircle, AlertTriangle, FileText, Award, Brain } from 'lucide-react'
import ScoreRing from '../ScoreRing'
import Card from '../ui/Card'
import Badge from '../ui/Badge'
import ScoreBar from '../ui/ScoreBar'
import EvidencePanel from '../EvidencePanel'
import LLMStatusNotice, { modelLabel } from '../LLMStatusNotice'

import type { AnalysisResponse, SkillMention } from '../../types/api'

interface TabProps {
  data: AnalysisResponse
}


const scoreColor = (v: number) => v >= 75 ? '#22C55E' : v >= 50 ? '#F59E0B' : '#EF4444'

export function ScoreFitTab({ data }: TabProps) {
  const {
    semantic_match_score,
    ats_keyword_score,
    signal_noise,
    matching_skills,
    missing_skills,
    top_matches = [],
    llm_evaluation: llm
  } = data

  const clarity = signal_noise?.clarity_score ?? 0
  const overall = Math.round(
    data.fit?.overall ?? semantic_match_score * 0.4 + ats_keyword_score * 0.35 + clarity * 0.25,
  )
  const overallC = scoreColor(overall)

  const topImprovements = llm?.top_improvements || []
  const ruleBased = Boolean(data.llm_status?.fallback_used)
  const matchReasoning  = llm?.job_match_reasoning || ""

  // Each component of the score can show the lines that produced it. The claim
  // the product makes is that the number is explainable; this is where it has
  // to be true.
  const [openComponent, setOpenComponent] = useState<string | null>(null)
  const toggle = (name: string) => setOpenComponent(current => (current === name ? null : name))
  const evidence = data.skill_evidence || {}

  const COMPONENTS = {
    semantic: {
      title: 'Semantic Match',
      subtitle: 'the resume lines closest in meaning to the job description',
      mentions: top_matches.map(m => ({
        section: `${Math.round(m.score)}% match`,
        sentence: m.sentence,
        quantified: false,
      })),
      empty: 'No resume sentence was close enough to the job description to show.',
    },
    coverage: {
      title: 'ATS Keyword Coverage',
      subtitle: 'the strongest line behind each matched skill',
      // One line per matched skill — the one that earned the weight. Showing
      // every mention would bury the answer in repetition of the skills list.
      mentions: matching_skills
        .map(skill => {
          const found = evidence[skill.toLowerCase()] || evidence[skill]
          const best = found?.mentions?.[0]
          return best ? { ...best, section: `${skill} · ${best.section}` } : null
        })
        .filter((m): m is SkillMention => m !== null)
        .slice(0, 8),
      empty: 'None of the job\'s skills appear in the resume.',
    },
    clarity: {
      title: 'Resume Clarity',
      subtitle: 'the phrases holding this score down',
      mentions: (signal_noise?.weak_phrases_found ?? []).slice(0, 8).map(phrase => ({
        section: 'weak phrase',
        sentence: phrase,
        quantified: false,
      })),
      empty: 'No weak phrases found — this score is being held down by sentence length or a shortage of quantified lines rather than by specific wording.',
    },
  }
  const open = openComponent ? COMPONENTS[openComponent as keyof typeof COMPONENTS] : null

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16 }} className="animate-fade-up">

      {/* Score row */}
      <Card padding={24} borderTop={`4px solid ${overallC}`}>
        <div style={{ display:'flex', alignItems:'center', gap:32, flexWrap:'wrap' }}>
          <ScoreRing score={overall} label="Overall Match" color={overallC} size={120} />
          <div style={{ flex:1, minWidth:200 }}>
            <p style={{ fontSize:'0.7rem', fontWeight:700, color:'#9CA3AF', textTransform:'uppercase', letterSpacing:'0.07em', marginBottom:14 }}>Match Score Breakdown</p>
            <ScoreBar label="Semantic Match" value={semantic_match_score} gradient="linear-gradient(90deg,#5147E5,#8B7CF6)"
              onSelect={() => toggle('semantic')} selected={openComponent === 'semantic'} />
            <ScoreBar label="ATS Keyword Coverage" value={ats_keyword_score} gradient="linear-gradient(90deg,#8B7CF6,#A78BFA)"
              onSelect={() => toggle('coverage')} selected={openComponent === 'coverage'} />
            <ScoreBar label="Resume Clarity" value={clarity} gradient="linear-gradient(90deg,#22C55E,#16A34A)"
              onSelect={() => toggle('clarity')} selected={openComponent === 'clarity'} />
            {open && (
              <EvidencePanel title={open.title} subtitle={open.subtitle}
                mentions={open.mentions} emptyMessage={open.empty} />
            )}
          </div>
          <div style={{ display:'flex', gap:16 }}>
            <ScoreRing score={semantic_match_score} label="Semantic" color="#5147E5" size={96} />
            <ScoreRing score={ats_keyword_score}    label="ATS"      color="#8B7CF6" size={96} />
          </div>
        </div>
      </Card>

      {/* Why the AI sections below are missing, when they are */}
      <LLMStatusNotice status={data.llm_status} />

      {/* AI Job Match Reasoning */}
      {matchReasoning && (
        <Card padding={20} borderLeft="4px solid #5147E5">
          <div style={{ display:'flex', alignItems:'center', gap:8, marginBottom:8 }}>
            <Brain size={18} color="#5147E5" />
            <h3 style={{ fontWeight:700, color:'#1A1D2E', fontSize:'0.95rem', margin:0 }}>{ruleBased ? 'Fit Reasoning' : 'AI Fit Reasoning'}</h3>
            {ruleBased && (
              <Badge variant="warn" style={{ fontSize:'0.62rem', marginLeft:'auto' }}>Rule-based</Badge>
            )}
            {/* Named by the response, not hardcoded: the badge read "Qwen 3.6 27b"
                for months after the chain moved to a different model. */}
            {!ruleBased && modelLabel(data.llm_status?.model) && (
              <Badge variant="accent" style={{ fontSize:'0.62rem', marginLeft:'auto' }}>
                {modelLabel(data.llm_status?.model)}
              </Badge>
            )}
          </div>
          <p style={{ fontSize:'0.85rem', color:'#4B5563', lineHeight:1.65, margin:0 }}>{matchReasoning}</p>
        </Card>
      )}

      {/* Metrics */}
      <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:12 }}>
        {[
          { label:'Matching Skills',  val:matching_skills.length,            g:'linear-gradient(135deg,#22C55E,#16A34A)', icon:CheckCircle },
          { label:'Skill Gaps',       val:missing_skills.length,             g:'linear-gradient(135deg,#EF4444,#DC2626)', icon:AlertTriangle },
          { label:'Clarity Score',    val:Math.round(clarity), unit:'/100',  g:'linear-gradient(135deg,#5147E5,#8B7CF6)', icon:FileText },
          { label:'Quantified Lines', val:signal_noise?.quantified_sentences??0, g:'linear-gradient(135deg,#F59E0B,#D97706)', icon:Award },
        ].map((m,i) => (
          <div key={i} className="metric-card">
            <p style={{ fontSize:'0.65rem', fontWeight:700, color:'#9CA3AF', textTransform:'uppercase', letterSpacing:'0.07em', marginBottom:8 }}>{m.label}</p>
            <div style={{ display:'flex', alignItems:'baseline', gap:2 }}>
              <span style={{ fontSize:'2rem', fontWeight:800, background:m.g, WebkitBackgroundClip:'text', WebkitTextFillColor:'transparent', backgroundClip:'text', fontVariantNumeric:'tabular-nums' }}>{m.val}</span>
              {m.unit && <span style={{ fontSize:'0.8rem', color:'#9CA3AF' }}>{m.unit}</span>}
            </div>
          </div>
        ))}
      </div>

      {/* Top Actionable Improvements */}
      {topImprovements.length > 0 && (
        <Card padding={20} borderLeft="4px solid #22C55E">
          <div style={{ display:'flex', alignItems:'center', gap:8, marginBottom:12 }}>
            <div style={{ width:28, height:28, background:'#F0FDF4', borderRadius:8, display:'flex', alignItems:'center', justifyContent:'center' }}>
              <CheckCircle size={14} color="#22C55E" />
            </div>
            <span style={{ fontWeight:700, fontSize:'0.875rem', color:'#1A1D2E' }}>Top Actionable Improvements</span>
          </div>
          <ol style={{ display:'flex', flexDirection:'column', gap:10, listStyle:'none', margin:0, padding:0 }}>
            {topImprovements.map((item, i) => (
              <li key={i} style={{ display:'flex', alignItems:'flex-start', gap:10, fontSize:'0.83rem', color:'#374151' }}>
                <span style={{ width:20, height:20, borderRadius:'50%', background:'#EEF0FE', color:'#5147E5', fontSize:'0.7rem', fontWeight:700, display:'flex', alignItems:'center', justifyContent:'center', flexShrink:0, marginTop:1 }}>
                  {i + 1}
                </span>
                {item}
              </li>
            ))}
          </ol>
        </Card>
      )}

      {/* Top Matches — the radar that sat beside this plotted Semantic, ATS and
          Clarity, the same three numbers as the rings and bars at the top of
          this tab, plus two derived from counts already in the metric row. */}
      <div>
        <Card padding={20}>
          <p style={{ fontSize:'0.75rem', fontWeight:700, color:'#374151', marginBottom:12 }}>Top Matching Segments</p>
          <div style={{ display:'flex', flexDirection:'column', gap:8, maxHeight:200, overflowY:'auto' }}>
            {top_matches.map((m,i) => (
              <div key={i} style={{ display:'flex', gap:10, padding:'8px 10px', background:'#F8F9FC', borderRadius:8, border:'1px solid #F0F1F5' }}>
                <Badge variant="accent" style={{ flexShrink:0, alignSelf:'flex-start', marginTop:1 }}>{m.score.toFixed(0)}%</Badge>
                <p style={{ fontSize:'0.72rem', color:'#6B7280', lineHeight:1.5 }}>{m.sentence}</p>
              </div>
            ))}
          </div>
        </Card>
      </div>

    </div>
  )
}

export default ScoreFitTab
