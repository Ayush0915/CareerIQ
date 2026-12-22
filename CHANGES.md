# Demo fixes, 22 December 2026

Written against commit `072cad7`, then re-applied on top of `2493481` (TypeScript
frontend, LLM quota handling, `llm_status`) with a 3-way merge, so neither set of
changes is lost. Setup is unchanged; follow the README.

| Fix | Files | Why |
|---|---|---|
| Replaced AI models OpenRouter has withdrawn | `backend/core/config.py`, `backend/.env.example`, `DOCUMENTATION.md` | AI feedback would have come back empty |
| Section headings must be a whole line | `backend/services/section_parser.py` | A bullet with "tools" in it opened a Skills section and cost 18 points |
| Month and MM/YYYY dates are counted | `backend/services/date_ranges.py` (new), `experience_detector.py`, `recency.py` | Finished jobs counted as 0 years and cost 20 points |
| "2-4 years" now means at least 2; company age is ignored | `experience_detector.py` | "In business for 15 years" was read as a requirement |
| Bullet rewriter accepts faithful rewrites | `backend/services/ai_coach.py` | Its check rejected a line its own prompt asks for |
| 10-digit phones are hidden from the AI provider; year ranges are not | `backend/core/redact.py` | Privacy |
| Name and phone are hidden in the bullet rewriter too | `backend/services/ai_coach.py` | The name was being sent |
| AI failures show a clear message | `backend/routers/ai_coach.py`, `AICoach.tsx`, `InterviewPrep.tsx` | Users were told to check `backend/.env` |
| A dropped connection shows an error | `frontend/src/hooks/useAnalysis.ts` | It silently returned to the home page |
| Loading screen has no invented scores; gauge drawn correctly | `LoadingScreen.tsx`, `ScoreRing.tsx` | 88%, 100%, 74% and 60% were hard-coded |
| Labels match the app: 7 ATS checks, 2 coaching tools, no "Qwen" | `App.tsx`, `OverviewTab.tsx`, `SkillsTab.tsx`, `ATSBreakdown.tsx` | They were wrong |
| Sidebar shows real ATS format and contact results | `ScoreSidebar.tsx` | Both always said Pass |

New tests: `tests/test_demo_fixes.py`, `frontend/src/hooks/useAnalysis.test.tsx`.

## Checked

- 620 backend tests and 49 frontend tests pass; lint, type check and build pass.
- Frontend tests also pass on Node 25+, whose built-in `localStorage` global used
  to shadow jsdom's (`src/test/setup.ts`).
- The AI-unavailable notice on the Overview tab is the `LLMStatusNotice` from
  `2493481`, which names the reason (no key, allowance spent, provider failed).
- `python evals/gate.py`: all six metrics equal the committed baseline.

| Same resume, different wording | Before | After |
|---|---|---|
| Years only: 2021 - 2023 | 66.5 | 66.5 |
| MM/YYYY: 06/2021 - 06/2023 | 46.6 | 66.4 |
| Bullet says "utilities" | 64.3 | 64.3 |
| Bullet says "tools" | 46.3 | 64.2 |

## Not checked

- Real AI answers: no API key was available, so a stand-in was used.
- The 1,759-pair public dataset was not re-run. Its published figures describe
  the code before these fixes and may differ slightly now.
- `tests/test_analyze_does_not_block_loop.py` measures timing. It failed once on a
  first run in a fresh copy and passed on every rerun. With a real key in
  `backend/.env`, the test suite can spend AI requests.
