"""Generative coaching features.

All calls go through :mod:`core.llm`, so they are async (no thread-per-socket),
share one client, and inherit model fallback.
"""
from __future__ import annotations

import asyncio
import logging
import re

from core import llm
from core.config import settings
from core.redact import redact_for_prompt
from core.tracing import trace_agent

from services.fabrication_guard import describe, find_fabrications
from services.parser import extract_contact_info

logger = logging.getLogger(__name__)

UNAVAILABLE = "AI coaching is unavailable right now. Please try again in a minute."

# Ceiling on one coaching call. Defined in core.config so the analysis path and
# the coaching path cannot drift apart; see the comment there for why an
# unbounded LLM call is the defect this closes.
LLM_DEADLINE_S = settings.llm_attempt_deadline_s


async def _safe_text(prompt: str, *, max_tokens: int, mode: str = "coach") -> str:
    """Run a text completion, degrading to a readable message on failure.

    Never surfaces the raw exception: the previous implementation returned
    "[Could not generate — {e}]" straight into the UI, leaking provider
    internals to the user.
    """
    try:
        with trace_agent("coach", model=settings.fast_model_chain[0], mode=mode):
            return await llm.with_attempts(
                lambda models: llm.complete_text(prompt, max_tokens=max_tokens, models=models),
                settings.fast_model_chain,
                label=f"Coaching ({mode})",
            )
    except (asyncio.TimeoutError, llm.LLMError) as exc:
        logger.error("Coaching generation failed after %d attempts: %s", settings.llm_attempts, exc or "timeout")
        return UNAVAILABLE


# ── Bullet rewriting ──────────────────────────────────────────────────────────

# The closing line the prompt asks for. It is commentary about the rewrite, not
# something the candidate pastes into a resume.
_KEY_CHANGE_RE = re.compile(r"^\W*key change\W.*$", re.I | re.M)


def _check_rewrite(source: str, content: str, skills) -> list:
    """Fabrications in the bullets, ignoring names in the "Key change" line.

    The prompt demands that line, and the guard then read its first capitalised
    word ("Stronger", "Replaced") as an invented name, so a faithful rewrite
    was rejected twice and the user was told the model had invented things.
    Numbers in it are still checked: a made-up figure is misleading anywhere.
    """
    found = find_fabrications(source, _KEY_CHANGE_RE.sub("", content), skills)
    notes = "\n".join(_KEY_CHANGE_RE.findall(content))
    return found + [f for f in find_fabrications(source, notes, skills) if f.kind == "number"]


async def rewrite_bullets(weak_phrases: list[str], resume_text: str, job_description: str) -> str:
    # Runs with or without weak phrases. It used to return "No weak phrases
    # detected" without asking the model, so a resume with clean wording got
    # an empty card; a strong bullet can still be sharpened for this job.
    from services.rule_insights import candidate_bullets

    # Five regex passes over the whole document, run on a worker thread. The
    # text is redacted before it is truncated, not after: slicing first can cut
    # an email address in half and send the surviving fragment upstream.
    # Running it inline held the event loop for the duration — the same defect
    # already fixed in /analyze, in a handler that shares the same process.
    redacted = await asyncio.to_thread(
        lambda: redact_for_prompt(resume_text, extract_contact_info(resume_text))
    )
    # The bullets themselves, most relevant to this job first. The first 900
    # characters of a two-page resume are contact details and a skills list.
    bullets = await asyncio.to_thread(candidate_bullets, redacted, job_description, 8)
    excerpt = "\n".join(f"- {b}" for b in bullets) if bullets else redacted[:900]
    # What a rewrite may draw on: the whole (redacted) resume, so a tool named
    # in the skills list is not mistaken for an invention.
    source = redacted[:6000]

    prompt = _rewrite_prompt(weak_phrases, excerpt, job_description)
    content = await _safe_text(prompt, max_tokens=450)
    if content == UNAVAILABLE:
        return content

    # The prompt asks the model not to invent metrics. This is the part that
    # checks, because an instruction is a request and not a guarantee — and a
    # fabricated number in a resume is a question the candidate cannot answer
    # in the interview it earns them.
    from services.skill_extractor import load_skills

    skills = await asyncio.to_thread(load_skills)
    fabrications = await asyncio.to_thread(_check_rewrite, source, content, skills)
    if not fabrications:
        return content

    logger.warning(
        "Bullet rewrite invented %d thing(s); retrying once: %s",
        len(fabrications),
        describe(fabrications),
    )
    retry = await _safe_text(
        _rewrite_prompt(weak_phrases, excerpt, job_description, correction=describe(fabrications)),
        max_tokens=450,
    )
    if retry == UNAVAILABLE:
        return UNAVAILABLE

    if not await asyncio.to_thread(_check_rewrite, source, retry, skills):
        return retry

    # Two attempts, both inventing. Returning the better-looking of two
    # fabrications would be the worst available outcome: the user cannot tell
    # which numbers are theirs, and the whole point of the feature is that they
    # can paste the result into a resume.
    # UNAVAILABLE hands over to the rule-based rewrite of the candidate's own
    # lines, which cannot invent anything, so the card is never empty.
    logger.error("Bullet rewrite invented content twice; using the rule-based rewrite")
    return UNAVAILABLE


def _rewrite_prompt(
    weak_phrases: list[str],
    excerpt: str,
    job_description: str,
    correction: str = "",
) -> str:
    correction_block = ""
    if correction:
        correction_block = (
            "\n\nYour previous attempt was rejected because it introduced "
            f"{correction}. Every number, tool and name in your answer must "
            "already appear in the resume excerpt above. If a bullet has no "
            "metric, make it specific about what was built and leave the "
            "quantity out."
        )

    focus = (
        f"WEAK PHRASES found in the resume: {', '.join(weak_phrases[:8])}"
        if weak_phrases
        else "The resume has no weak phrases. Sharpen its strongest bullets for this "
        "job instead: lead with the outcome and use the job's terms where the "
        "resume supports them."
    )
    return f"""You are an elite resume coach who has helped thousands of candidates land engineering roles.

{focus}

TARGET JOB DESCRIPTION:
{job_description[:600]}

RESUME BULLETS (most relevant to the job first):
{excerpt}

Rewrite exactly 4 of these bullets, improved. Rules:
- Start each with a strong past-tense action verb (Engineered, Architected, Spearheaded, Optimized)
- Use only numbers that already appear in the resume excerpt. Do not invent metrics.
- Do not introduce tools, technologies or employers the excerpt does not mention
- Align language to the job description keywords
- Each bullet at most 20 words

Format:
• [Rewritten bullet 1]
• [Rewritten bullet 2]
• [Rewritten bullet 3]
• [Rewritten bullet 4]

Then one line: **Key change:** [what made these stronger]{correction_block}"""


# ── Cover letter ──────────────────────────────────────────────────────────────

async def generate_skill_roadmap(missing_skills: list[str], job_description: str) -> str:
    if not missing_skills:
        return (
            "You already match the critical skills for this role. Focus on deepening "
            "your expertise and building portfolio projects that demonstrate it."
        )

    prompt = f"""You are a senior engineering mentor building a focused learning plan.

Skills to acquire: {", ".join(missing_skills[:6])}
Target role context: {job_description[:500]}

Create a 30-day sprint roadmap in exactly this format:

**Week 1 — Foundation: [Skill]**
Goal: [one-line goal]
Resource: [type of resource and what to search for — do not invent URLs]
Daily action: [15-30 min daily task]

**Week 2 — Application: [Skill]**
Goal: [one-line goal]
Resource: [type of resource and what to search for]
Daily action: [task]

**Week 3 — Advanced: [Skill]**
Goal: [one-line goal]
Resource: [type of resource and what to search for]
Daily action: [task]

**Week 4 — Portfolio Project**
Build: [specific mini-project using all the skills above]
Outcome: [what to add to the resume afterwards]

Keep each section under 40 words. Name real tools. Never fabricate a URL."""

    return await _safe_text(prompt, max_tokens=500)


# ── Interview prep ────────────────────────────────────────────────────────────

# ── Dispatcher ────────────────────────────────────────────────────────────────

# One call per requested mode, generated on demand. Cover letters, LinkedIn
# summaries and interview questions were dropped: each cost a request from a
# hard daily budget to produce output any chat assistant writes just as well.
# Both remaining modes are anchored to the user's own resume text.
COACHING_MODES = ("bullets", "roadmap")

MODE_LABELS = {
    "bullets": "Improved bullet points",
    "roadmap": "30-day skill roadmap",
}


async def generate_one(
    mode: str,
    *,
    weak_phrases: list[str] | None = None,
    missing_skills: list[str] | None = None,
    job_description: str = "",
    resume_text: str = "",
) -> str:
    """Generate exactly one coaching artefact."""
    weak = weak_phrases or []
    missing = missing_skills or []

    if mode == "bullets":
        return await rewrite_bullets(weak, resume_text, job_description)
    if mode == "roadmap":
        return await generate_skill_roadmap(missing, job_description)

    raise ValueError(f"Unknown coaching mode {mode!r}; expected one of {COACHING_MODES}")


async def generate_with_fallback(
    mode: str,
    *,
    weak_phrases: list[str] | None = None,
    missing_skills: list[str] | None = None,
    job_description: str = "",
    resume_text: str = "",
) -> tuple[str, str]:
    """One coaching artefact and where it came from: ``"ai"`` or ``"rules"``.

    The AI is tried first (with its retries). If it still does not answer, the
    user gets the rule-based version built from their own resume and gaps
    instead of an error.
    """
    from services.rule_insights import rule_based_bullets, rule_based_roadmap

    content = await generate_one(
        mode,
        weak_phrases=weak_phrases,
        missing_skills=missing_skills,
        job_description=job_description,
        resume_text=resume_text,
    )
    if content != UNAVAILABLE:
        return content, "ai"
    if mode == "bullets":
        return rule_based_bullets(weak_phrases or [], resume_text, job_description), "rules"
    return rule_based_roadmap(missing_skills or []), "rules"
