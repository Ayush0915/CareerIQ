import asyncio
import datetime
import json
import logging
import os
import tempfile
import time

from core import llm
from core.config import settings
from core.limiter import limiter
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from models.schemas import (
    AnalysisResponse,
    ExperienceInfo,
    FitBreakdown,
    HiddenTextInfo,
    LLMEvaluation,
    LLMStatus,
    TopMatch,
)
from services.ats_simulator import simulate_ats
from services.calibration import describe as describe_calibration
from services.evidence import (
    evidence_payload,
    evidence_ratio,
    gather_evidence,
    unsupported_skills,
    weighted_coverage,
)
from services.experience_detector import detect_experience
from services.jd_requirements import classify_jd_skills
from services.llm_evaluator import llm_master_evaluate
from services.parser import extract_text_from_docx, extract_text_from_pdf, parse_resume
from services.recommender import (
    get_matching_skills,
    get_missing_skills,
)
from services.rule_insights import build_rule_based_evaluation
from services.scoring import compute_fit
from services.section_parser import parse_sections, score_sections
from services.signal_noise_analyzer import analyze_signal_to_noise
from services.similarity import calculate_similarity
from services.skill_agent import extract_with_agent
from services.skill_extractor import extract_skills_from_text, load_skills
from services.skill_gap_analyzer import classify_skill_gaps, missing_must_haves
from services.what_if import project_gains

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_FILE_SIZE  = settings.max_file_size_bytes
MAX_JD_LENGTH  = settings.max_jd_length


_FALLBACK_NOTE = (
    "The insights below are rule-based — built from your skill gaps, scores and "
    "resume wording — so nothing is left empty."
)


def _llm_status(sections_present: bool) -> LLMStatus:
    """Explain the AI sections’ absence, so the front end need not guess.

    Deliberately consults the provider state rather than only the result: a
    spent daily allowance and a one-off provider error both produce ``None``
    here, and only the first can be given a time to come back.
    """
    state = llm.availability()

    if state["reason"] == "quota_exhausted":
        reset_at = float(state["retry_at"] or 0.0)
        when = datetime.datetime.fromtimestamp(reset_at, datetime.timezone.utc)
        return LLMStatus(
            available=False,
            reason="quota_exhausted",
            retry_at=when.isoformat(timespec="minutes"),
            retry_after_s=max(0, int(reset_at - time.time())),
            message=(
                f"AI analysis is unavailable until {when:%H:%M} UTC — today’s "
                f"free-model allowance is spent. {_FALLBACK_NOTE}"
            ),
            fallback_used=True,
        )

    if state["reason"] == "not_configured":
        return LLMStatus(
            available=False,
            reason="not_configured",
            message=f"AI analysis is off — no model API key is configured. {_FALLBACK_NOTE}",
            fallback_used=True,
        )

    if not sections_present:
        return LLMStatus(
            available=False,
            reason="failed",
            message=(
                f"The AI model did not answer after {settings.llm_attempts} attempts. "
                f"{_FALLBACK_NOTE} Run the analysis again to retry the AI."
            ),
            fallback_used=True,
        )

    return LLMStatus(available=True, model=settings.model_chain[0])


def _run_sync(fn, *args):
    """Run a synchronous function in the default thread pool (non-blocking)."""
    loop = asyncio.get_running_loop()
    return loop.run_in_executor(None, fn, *args)


@router.post(
    "/analyze",
    # The route returns a StreamingResponse, so FastAPI cannot infer the
    # payload shape and AnalysisResponse was absent from the OpenAPI schema
    # entirely — which meant no generated client types for the one endpoint
    # that matters. Declaring it here documents the `complete` event body.
    responses={
        200: {
            "description": (
                "Server-sent events. Each line is `data: {...}` carrying either "
                "`{event: 'progress', progress, message}`, "
                "`{event: 'complete', progress: 100, result: AnalysisResponse}`, "
                "or `{event: 'error', message}`."
            ),
            "model": AnalysisResponse,
            "content": {"text/event-stream": {}},
        }
    },
)
@limiter.limit(settings.rate_limit)
async def analyze_resume(
    request: Request,
    file: UploadFile = File(...),
    job_description: str | None = Form(""),
    job_description_file: UploadFile | None = File(None),
):
    t0 = time.perf_counter()

    # ── Input validation ──────────────────────────────────────────────────────
    ext = (file.filename or "").rsplit(".", 1)[-1].lower()
    if ext not in {"pdf", "docx"}:
        raise HTTPException(400, detail="Only PDF and DOCX files are supported.")

    # ── File size check ───────────────────────────────────────────────────────
    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_FILE_SIZE:
        raise HTTPException(413, detail=f"File exceeds {MAX_FILE_SIZE // 1024 // 1024} MB limit.")

    # ── Magic-byte validation ──────────────────────────────────────────────────
    if ext == "pdf" and not raw_bytes.startswith(b"%PDF-"):
        raise HTTPException(400, detail="File content doesn't match its extension.")
    if ext == "docx" and not raw_bytes.startswith(b"PK\x03\x04"):
        raise HTTPException(400, detail="File content doesn't match its extension.")

    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{ext}") as tmp:
        tmp.write(raw_bytes)
        tmp_path = tmp.name

    tmp_jd_path = None
    jd = (job_description or "").strip()

    # If pasted text isn't provided, check for job_description_file
    if not jd and job_description_file:
        jd_ext = (job_description_file.filename or "").rsplit(".", 1)[-1].lower()
        if jd_ext not in {"pdf", "docx"}:
            os.unlink(tmp_path)
            raise HTTPException(400, detail="Job description file must be PDF or DOCX.")

        jd_bytes = await job_description_file.read()
        if len(jd_bytes) > MAX_FILE_SIZE:
            os.unlink(tmp_path)
            raise HTTPException(413, detail=f"Job description file exceeds {MAX_FILE_SIZE // 1024 // 1024} MB limit.")

        if jd_ext == "pdf" and not jd_bytes.startswith(b"%PDF-"):
            os.unlink(tmp_path)
            raise HTTPException(400, detail="Job description file content doesn't match its extension.")
        if jd_ext == "docx" and not jd_bytes.startswith(b"PK\x03\x04"):
            os.unlink(tmp_path)
            raise HTTPException(400, detail="Job description file content doesn't match its extension.")

        with tempfile.NamedTemporaryFile(delete=False, suffix=f".{jd_ext}") as tmp_jd:
            tmp_jd.write(jd_bytes)
            tmp_jd_path = tmp_jd.name

        if jd_ext == "pdf":
            jd = extract_text_from_pdf(tmp_jd_path).strip()
        else:
            jd = extract_text_from_docx(tmp_jd_path).strip()

    if len(jd) < 30:
        os.unlink(tmp_path)
        if tmp_jd_path:
            os.unlink(tmp_jd_path)
        raise HTTPException(400, detail="Job description is too short. Please paste or upload more content.")
    if len(jd) > MAX_JD_LENGTH:
        jd = jd[:MAX_JD_LENGTH]

    async def stream_analysis_events():
        try:
            # ── Phase 1: Parse resume ─────────────────────────────────────────
            try:
                parse_result = parse_resume(tmp_path)
            except ValueError as ve:
                yield f"data: {json.dumps({'event': 'error', 'message': str(ve)})}\n\n"
                return

            resume_raw   = parse_result["raw_text"]
            contact_info = parse_result.get("contact_info", {})
            word_count   = parse_result.get("word_count", 0)
            hidden_text  = parse_result.get("hidden_text") or {}

            if word_count < 30:
                yield f"data: {json.dumps({'event': 'error', 'message': 'Resume appears to contain too little text. Is it a scanned image PDF?'})}\n\n"
                return

            # Emit Phase 1 Progress Event (25%)
            yield f"data: {json.dumps({'event': 'progress', 'progress': 25, 'message': 'Resume parsed successfully'})}\n\n"
            await asyncio.sleep(0.01)

            # ── Phase 2: Skill extraction ────────────────────────────────────
            # Both sides are passed RAW: extract_skills_from_text normalizes
            # internally, so the resume and the JD can never be normalized
            # differently again.
            #
            # Everything from here to the end of phase 3 runs in a worker
            # thread rather than inline. It is all CPU-bound, and an async
            # generator that calls it directly owns the event loop for the
            # whole duration — nothing else in the process gets served, health
            # checks included. Measured against the deployed 0.1-CPU instance:
            # /health went from 1ms to 15.1s during a single analysis, blew the
            # platform's 5s health-check timeout, and the instance was killed
            # and restarted mid-request. The symptom presented as a service
            # crash-looping; it was in fact just busy.
            #
            # onnxruntime releases the GIL during inference, so a worker thread
            # really does hand the loop back rather than only appearing to.
            def _extract() -> tuple[list[str], list[str], list[str]]:
                skills = load_skills()
                return (
                    skills,
                    extract_skills_from_text(resume_raw, skills),
                    extract_skills_from_text(jd, skills),
                )

            skills_list, resume_skills, jd_skills = await _run_sync(_extract)

            # Emit Phase 2 Progress Event (50%)
            yield f"data: {json.dumps({'event': 'progress', 'progress': 50, 'message': 'Skill extraction complete'})}\n\n"
            await asyncio.sleep(0.01)

            # ── Phase 3: Similarity & ATS calculation ───────────────────────
            # Evidence-weighted coverage: a skill demonstrated in an
            # experience bullet counts for far more than the same word sitting
            # in a comma-separated list.
            # The embedding call dominates this block, so it goes to the same
            # worker thread as the rest rather than being awaited separately —
            # one hand-off instead of nine.
            def _score() -> dict:
                evidence_map = gather_evidence(resume_raw, skills_list)
                # What the posting requires versus merely prefers. Computed
                # once and shared by coverage and the gap classifier, so the
                # score and the advice cannot disagree about which is which.
                priorities = classify_jd_skills(jd, skills_list)
                similarity = calculate_similarity(resume_raw, jd)
                absent = get_missing_skills(resume_skills, jd_skills)
                return {
                    "evidence": evidence_map,
                    "priorities": priorities,
                    "keyword_score": weighted_coverage(evidence_map, jd_skills, priorities),
                    "sim": similarity,
                    "missing": absent,
                    "matching": get_matching_skills(resume_skills, jd_skills),
                    "gap": classify_skill_gaps(absent, jd_skills, jd, priorities),
                    "must_haves": missing_must_haves(absent, priorities),
                    "signal": analyze_signal_to_noise(resume_raw),
                    "ats_sim": simulate_ats(resume_raw, jd),
                }

            scored = await _run_sync(_score)
            evidence      = scored["evidence"]
            keyword_score = scored["keyword_score"]
            sim           = scored["sim"]
            missing       = scored["missing"]
            matching      = scored["matching"]
            gap           = scored["gap"]
            signal        = scored["signal"]
            ats_sim       = scored["ats_sim"]
            priorities    = scored["priorities"]
            must_haves    = scored["must_haves"]

            # Emit Phase 3 Progress Event (75%)
            yield f"data: {json.dumps({'event': 'progress', 'progress': 75, 'message': 'Similarity calculation complete'})}\n\n"
            await asyncio.sleep(0.01)

            # ── Phase 4: AI & LLM analysis ──────────────────────────────────
            llm_result            = None
            experience_info       = None
            section_scores_result = None

            async def _run_exp():
                return await _run_sync(detect_experience, resume_raw, jd)

            async def _run_sections():
                sections = await _run_sync(parse_sections, resume_raw)
                return await _run_sync(score_sections, sections)

            # The LLM call is awaited directly — it is network-bound, so it no
            # longer occupies a thread from the executor.  The two CPU-bound
            # helpers still go through the pool.
            # Two agents, one round trip each, run together: the evaluator
            # judges fit, the extractor names skills and must quote for them.
            # Separate calls rather than one prompt doing both, because the
            # extraction can be verified in code and the judgement cannot —
            # mixing them would put an unverifiable claim in the same response
            # as a verifiable one and invite trusting both equally.
            llm_raw, exp_raw, section_raw, agent_raw = await asyncio.gather(
                llm_master_evaluate(resume_raw, jd, contact_info),
                _run_exp(),
                _run_sections(),
                extract_with_agent(resume_raw, contact_info),
                return_exceptions=True,
            )

            # llm_master_evaluate returns a validated LLMEvaluation or None; a
            # provider-enforced schema means there is nothing left to coerce.
            if isinstance(llm_raw, LLMEvaluation):
                llm_result = llm_raw
            elif isinstance(llm_raw, Exception):
                logger.warning("LLM evaluation failed: %s", llm_raw)

            if isinstance(exp_raw, dict):
                experience_info = ExperienceInfo(**exp_raw)
            elif isinstance(exp_raw, Exception):
                logger.warning("Experience detection failed: %s", exp_raw)

            if isinstance(section_raw, dict):
                section_scores_result = section_raw
            elif isinstance(section_raw, Exception):
                logger.warning("Section scoring failed: %s", section_raw)

            agent_result = None
            if isinstance(agent_raw, Exception):
                logger.warning("Skill agent failed: %s", agent_raw)
            elif agent_raw is not None and agent_raw.called and agent_raw.verified:
                agent_result = agent_raw
                # Union, not replacement. A model that misses a skill the
                # taxonomy would have found must not cost the candidate that
                # skill, and a verified skill the taxonomy does not know about
                # is the whole reason for asking a model at all.
                agent_only = sorted(set(agent_raw.verified) - set(resume_skills))
                if agent_only:
                    logger.info("Skill agent added %d skill(s): %s", len(agent_only), agent_only)
                    resume_skills = sorted({*resume_skills, *agent_raw.verified})
                    matching = get_matching_skills(resume_skills, jd_skills)
                    missing = get_missing_skills(resume_skills, jd_skills)

            # One scoring function, shared with the evaluation harness, so the
            # number measured offline is the number the user is shown.
            fit = compute_fit(
                semantic_score=sim["final_score"],
                coverage_score=keyword_score,
                clarity_score=signal.get("clarity_score", 0.0),
                detected_years=(experience_info.detected_years if experience_info else 0),
                required_years=(experience_info.required_years if experience_info else 0),
                jd_text=jd,
                evidence_ratio_value=evidence_ratio(evidence),
                unsupported=unsupported_skills(evidence),
            )

            # Cheap enough to compute for every analysis: no model call, a few
            # hundred microseconds of arithmetic through the same scorer.
            what_if = await _run_sync(
                lambda: project_gains(
                    evidence,
                    jd_skills,
                    {
                        "semantic_score": sim["final_score"],
                        "clarity_score": signal.get("clarity_score", 0.0),
                        "detected_years": (experience_info.detected_years if experience_info else 0),
                        "required_years": (experience_info.required_years if experience_info else 0),
                        "jd_text": jd,
                        "unsupported": unsupported_skills(evidence),
                    },
                    priorities,
                )
            )

            elapsed = round(time.perf_counter() - t0, 2)
            logger.info(f"Analysis complete in {elapsed}s | skills={len(resume_skills)} | score={sim['final_score']}")

            # The AI sections are never left empty: when the model did not
            # answer, the same shape is filled from the deterministic analysis.
            rule_based = None
            if llm_result is None:
                rule_based = build_rule_based_evaluation(
                    matching=matching,
                    missing=missing,
                    priorities=priorities,
                    signal=signal,
                    section_scores=section_scores_result,
                    experience=experience_info.model_dump() if experience_info else None,
                    fit_overall=fit.overall,
                    ats_top_issues=(ats_sim or {}).get("top_issues"),
                    seed=f"{resume_raw}\x1f{jd}",
                )

            response_data = AnalysisResponse(
                semantic_match_score  = sim["final_score"],
                ats_keyword_score     = keyword_score,
                resume_skills         = resume_skills,
                jd_skills             = jd_skills,
                matching_skills       = matching,
                missing_skills        = missing,
                top_matches           = [TopMatch(sentence=s, score=sc) for s, sc in sim["top_matches"]],
                skill_gap_analysis    = gap,
                missing_must_haves    = must_haves,
                what_if               = [w.to_dict() for w in what_if],
                skill_agent           = agent_result.to_dict() if agent_result else None,
                calibration           = describe_calibration(fit.overall),
                jd_skill_priorities   = priorities,
                signal_noise          = signal,
                total_skills_detected = len(resume_skills),
                llm_evaluation        = llm_result.public() if llm_result else rule_based,
                experience_info       = experience_info,
                section_scores        = section_scores_result,
                ats_simulation        = ats_sim,
                # Only for the skills actually on screen, so the payload does
                # not carry the working for skills nobody asked about.
                skill_evidence        = evidence_payload(
                    evidence, list({*resume_skills, *jd_skills})
                ),
                hidden_text           = HiddenTextInfo(**hidden_text) if hidden_text else None,
                llm_status            = _llm_status(llm_result is not None),
                fit                   = FitBreakdown(**fit.to_dict()),
                contact_info          = contact_info,
                word_count            = word_count,
                processing_time_s     = elapsed,
                job_description       = jd,
                resume_text           = resume_raw,
            ).model_dump()

            # Emit Phase 4 Completion Event (100%)
            yield f"data: {json.dumps({'event': 'complete', 'progress': 100, 'result': response_data})}\n\n"

        except Exception as e:
            logger.exception(f"Unexpected error in /analyze stream: {e}")
            yield f"data: {json.dumps({'event': 'error', 'message': f'Analysis failed: {str(e)}'})}\n\n"
        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass
            if tmp_jd_path:
                try:
                    os.unlink(tmp_jd_path)
                except Exception:
                    pass

    return StreamingResponse(
        stream_analysis_events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )
