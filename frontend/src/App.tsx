import { useState, useEffect } from 'react'
import {
  CheckCircle2, Shield, Zap, BarChart3,
  ArrowRight, X as XIcon,
  ShieldCheck, Brain, Sparkles
} from 'lucide-react'
import UploadSection from './components/UploadSection'
import type { UploadSectionProps } from './components/UploadSection'
import ResultsDashboard from './components/ResultsDashboard'
import LoadingScreen from './components/LoadingScreen'
import { useAnalysis } from './hooks/useAnalysis'
import { useTypewriter } from './hooks/useTypewriter'
import Card from './components/ui/Card'
import Badge from './components/ui/Badge'


/* ────────────────────────────────────────────
   HERO TYPEWRITER PHRASES (Edit phrases here)
──────────────────────────────────────────── */
export const HERO_TYPEWRITER_PHRASES = [
  'AI-powered resume analysis',
  'instant ATS scoring',
  'smart skill gap detection',
  'personalized interview prep',
]

/* ────────────────────────────────────────────
   LOGO MARK  (inline SVG — clean, modern)
──────────────────────────────────────────── */
function LogoMark({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 36 36" fill="none">
      <rect width="36" height="36" rx="10" fill="url(#lg)" />
      <text x="18" y="24" textAnchor="middle" fill="#fff"
        className="font-sans font-extrabold text-[15px] tracking-[-0.5px]">
        IQ
      </text>
      <defs>
        <linearGradient id="lg" x1="0" y1="0" x2="36" y2="36" gradientUnits="userSpaceOnUse">
          <stop stopColor="#5147E5"/>
          <stop offset="1" stopColor="#8B7CF6"/>
        </linearGradient>
      </defs>
    </svg>
  )
}

/* ────────────────────────────────────────────
   HEADER
──────────────────────────────────────────── */
function Header({ onLogoClick }: { onLogoClick: () => void }) {
  const [scrolled, setScrolled] = useState(false)
  useEffect(() => {
    const fn = () => setScrolled(window.scrollY > 8)
    window.addEventListener('scroll', fn)
    return () => window.removeEventListener('scroll', fn)
  }, [])

  return (
    <header className={`fixed top-0 left-0 right-0 z-50 h-[62px] bg-white/96 backdrop-blur-[16px] transition-all duration-250 ${
      scrolled ? 'border-b border-border shadow-[0_1px_12px_rgba(0,0,0,0.06)]' : 'border-b border-transparent shadow-none'
    }`}>
      <div className="max-w-[1160px] mx-auto px-7 h-full flex items-center justify-between">

        {/* Logo */}
        <button onClick={onLogoClick} className="flex items-center gap-2.5 border-none bg-transparent cursor-pointer p-0">
          <LogoMark size={36} />
          <span className="font-extrabold text-[1.05rem] text-navy tracking-[-0.02em]">
            Career<span className="text-accent">IQ</span>
          </span>
          <Badge variant="accent" className="ml-0.5 tracking-[0.04em]">
            BETA
          </Badge>
        </button>

        {/* Nav right */}
        <div className="flex items-center gap-4">
        </div>
      </div>
    </header>
  )
}

/* ────────────────────────────────────────────
   FLOATING STAT BADGE
──────────────────────────────────────────── */
/* ────────────────────────────────────────────
   RESULT PREVIEW MOCKUP (right column)
──────────────────────────────────────────── */

/* ────────────────────────────────────────────
   HERO
──────────────────────────────────────────── */
function HeroSection({ onStart }: { onStart: UploadSectionProps['onSubmit'] }) {
  const { displayedText, isPaused } = useTypewriter(HERO_TYPEWRITER_PHRASES, {
    typingSpeed: 50,
    deletingSpeed: 25,
    pauseDuration: 1500,
  })

  return (
    <div className="bg-bg pt-[62px] relative overflow-hidden">

      {/* Subtle dot-grid background */}
      <div className="absolute inset-0 pointer-events-none opacity-50 bg-[radial-gradient(circle,#D8DCFC_1px,transparent_1px)] bg-[size:28px_28px]" />

      {/* Gradient blob top-right and left-center */}
      <div className="absolute -top-[160px] -right-[160px] w-[520px] h-[520px] rounded-full bg-[radial-gradient(circle,rgba(81,71,229,0.10)_0%,transparent_65%)] pointer-events-none" />
      <div className="absolute top-[260px] -left-[60px] w-[360px] h-[360px] rounded-full bg-[radial-gradient(circle,rgba(139,124,246,0.08)_0%,transparent_65%)] pointer-events-none" />

      <div className="max-w-[1160px] mx-auto px-7 pt-10 pb-10 relative">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-10 md:gap-16 items-center">

          {/* ── LEFT COLUMN ── */}
          <div className="animate-fade-up">

            {/* Eyebrow */}
            <div className="inline-flex items-center gap-2 bg-accent-light border border-accent-mid rounded-full px-4 py-1.5 mb-6">
              <span className="w-1.75 h-1.75 rounded-full bg-accent inline-block animate-skeleton" />
              <span className="text-[0.72rem] font-bold text-accent tracking-[0.02em]">Free AI Resume Analyzer — No Sign-up</span>
            </div>

            {/* Headline */}
            <h1 className="text-[3.2rem] sm:text-[3.4rem] font-extrabold text-navy leading-[1.12] tracking-[-0.03em] mb-4.5">
              <div>Land more interviews with</div>
              {/* Every phrase is laid out invisibly in the same grid cell, so this
                  line is always as tall as the longest phrase wraps to. Its height
                  used to follow the typing, and the upload card, centred against
                  this column, moved up and down with it. */}
              <div className="grid">
                {HERO_TYPEWRITER_PHRASES.map((phrase) => (
                  <span key={phrase} aria-hidden="true" className="invisible [grid-area:1/1]">
                    {phrase}<span className="inline-block w-[3px] ml-1" />
                  </span>
                ))}
                <span className="[grid-area:1/1]">
                  <span className="bg-gradient-to-r from-accent to-[#8B7CF6] bg-clip-text text-transparent">
                    {displayedText}
                  </span>
                  <span
                    className={`inline-block w-[3px] h-[0.85em] bg-[#5147E5] ml-1 rounded-full align-middle ${
                      isPaused ? 'animate-cursor-blink' : 'opacity-100'
                    }`}
                  />
                </span>
              </div>
            </h1>

            {/* Subheadline */}
            <p className="text-[1.05rem] text-muted leading-[1.7] mb-8 max-w-[440px]">
              ATS scoring, skill gap detection, interview prep, and personalized AI coaching — all from a single resume upload.
            </p>

            {/* CTA buttons */}
            <div className="flex gap-3 mb-8 flex-wrap">
              <button
                onClick={() => document.getElementById('upload-card')?.scrollIntoView({ behavior:'smooth' })}
                className="btn-primary flex items-center gap-2 px-7 py-3.25 text-[0.9rem]"
              >
                <Sparkles size={16} />
                Analyze My Resume
                <ArrowRight size={15} />
              </button>
              <button
                className="btn-ghost flex items-center gap-1.75 px-5.5 py-3.25 text-[0.9rem] border-[1.5px] border-border text-navy-muted"
                onClick={() => document.getElementById('upload-card')?.scrollIntoView({ behavior:'smooth' })}
              >
                See Sample Report
              </button>
            </div>

            {/* Trust row */}
            <div className="flex gap-4.5 mt-5 flex-wrap">
              {[
                { icon:CheckCircle2, text:'No sign-up required' },
                { icon:Shield,       text:'Not stored on our servers' },
                { icon:Zap,          text:'Results in ~20s'     },
              ].map((t,i) => (
                <span key={i} className="flex items-center gap-1.25 text-[0.72rem] text-subtle font-medium">
                  <t.icon size={12} color="#22C55E" /> {t.text}
                </span>
              ))}
            </div>
          </div>

          {/* ── RIGHT COLUMN ── */}
          <div className="animate-slide-left flex flex-col gap-2">

            {/* Upload card */}
            <Card id="upload-card" className="p-7 sm:p-8 bg-white border border-[#E8EAF0] rounded-2xl shadow-[0_12px_40px_rgba(81,71,229,0.12),0_2px_10px_rgba(0,0,0,0.04)]">
              <div className="flex items-center gap-3 mb-5">
                <LogoMark size={38} />
                <div>
                  <p className="font-bold text-[0.95rem] text-navy m-0">Analyze Your Resume</p>
                  <p className="text-[0.72rem] text-subtle mt-0.5 mb-0">AI scoring · ATS simulation · Interview prep</p>
                </div>
              </div>
              <UploadSection onSubmit={onStart} />
            </Card>
          </div>
        </div>

        {/* ── STATS STRIP ── */}
        <div className="grid grid-cols-1 min-[480px]:grid-cols-2 md:grid-cols-4 gap-8 mt-8 pt-6 border-t border-border">
          {[
            { value:'7',              label:'ATS Checks Per Report', icon:BarChart3,   color:'#5147E5' },
            { value:'2',              label:'AI Coaching Tools',    icon:Brain,       color:'#22C55E' },
            { value:'~20s',           label:'Analysis Time',        icon:Zap,         color:'#F59E0B' },
            { value:'OpenRouter',    label:'AI Powered By',          icon:ShieldCheck, color:'#3B82F6' },
          ].map((s,i) => (
            <div key={i} className="text-center">
              <div className="w-10 h-10 rounded-xl flex items-center justify-center mx-auto mb-2.5" style={{ background: s.color + '14', border: `1px solid ${s.color}28` }}>
                <s.icon size={18} color={s.color} />
              </div>
              <div className="text-[1.6rem] font-extrabold text-navy leading-tight">{s.value}</div>
              <div className="text-[0.75rem] text-subtle mt-1 font-medium">{s.label}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}


/* ────────────────────────────────────────────
   ROOT APP
──────────────────────────────────────────── */
export default function App() {
  const { data, loading, error, progress, run, reset, loadAnalysis } = useAnalysis()
  return (
    <div className="min-h-screen font-sans">
      <Header onLogoClick={reset} />
      <main>
        {loading && <LoadingScreen progress={progress} />}
        {error && !loading && (
          <div className="min-h-screen bg-bg flex items-center justify-center pt-[62px]">
            <Card className="p-9 text-center max-w-[400px]">
              <div className="w-13 h-13 bg-danger-bg border border-danger-border rounded-xl flex items-center justify-center mx-auto mb-4.5">
                <XIcon size={22} color="#EF4444" />
              </div>
              <h3 className="font-bold text-navy mb-2">Analysis Failed</h3>
              <p className="text-danger text-[0.875rem] mb-5.5 leading-[1.6]">{error}</p>
              <button onClick={reset} className="btn-primary w-full justify-center">Try Again</button>
            </Card>
          </div>
        )}
        {!loading && data && <ResultsDashboard data={data} onReset={reset} onSelectAnalysis={loadAnalysis as (entry: unknown) => void} />}
        {!loading && !data && !error && <HeroSection onStart={(f, jd, jf) => run(f, jd, jf)} />}
      </main>
    </div>
  )
}
