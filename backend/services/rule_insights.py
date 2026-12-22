"""Rule-based insights, shown when the AI model does not answer.

Every AI section of the report used to go blank when the model timed out or the
free allowance was spent: no improvements, no interview questions, no fit
reasoning. Everything those sections need to say something useful is already
computed deterministically — the skill gaps and which of them the posting
requires, the weak phrases, the quantified lines, the experience match, the ATS
issues — so this builds the same shape of answer from those, and says so.

Nothing here is invented: every skill, phrase and number named comes from the
analysis of this resume against this posting. The wording is templated; the
content is not.
"""
from __future__ import annotations

import re
from typing import Any

from models.schemas import LLMEvaluationPublic

from services.signal_noise_analyzer import WEAK_PHRASES

# What to write instead of a weak opener. Only phrases with an honest
# replacement are listed: "responsible for X" becomes "Owned X", but a soft
# claim like "team player" has no rewrite, only advice to show it instead.
STRONGER = {
    "responsible for": "Owned",
    "was responsible for": "Owned",
    "in charge of": "Led",
    "worked on": "Built",
    "helped with": "Contributed to",
    "helped to": "Helped",
    "assisted in": "Supported",
    "involved in": "Delivered",
    "participated in": "Contributed to",
    "took part in": "Contributed to",
    "contributed to": "Delivered",
    "tasked with": "Delivered",
    "duties included": "Delivered",
    "duties include": "Delivered",
    "was part of": "Worked within",
    "supported the team": "Supported the team by",
    "tried to": "Worked to",
    "attempted to": "Worked to",
    "worked to improve": "Improved",
    "worked towards": "Drove",
}

_NUMBER = re.compile(r"\d")

# How a skill is written in a sentence. The analysis keys skills in lower case,
# which reads as a typo in prose ("Add postgresql and aws").
_DISPLAY = {
    "postgresql": "PostgreSQL", "mysql": "MySQL", "mongodb": "MongoDB", "fastapi": "FastAPI",
    "javascript": "JavaScript", "typescript": "TypeScript", "node.js": "Node.js", "nodejs": "Node.js",
    "graphql": "GraphQL", "github actions": "GitHub Actions", "gitlab ci": "GitLab CI",
    "ci/cd": "CI/CD", "rest api": "REST APIs", "rest apis": "REST APIs", "pytorch": "PyTorch",
    "tensorflow": "TensorFlow", "scikit-learn": "scikit-learn", "numpy": "NumPy", "dbt": "dbt",
    "ios": "iOS", "macos": "macOS", "devops": "DevOps", "mlops": "MLOps", "nosql": "NoSQL",
    "next.js": "Next.js", "vue.js": "Vue.js", "c#": "C#", "c++": "C++", ".net": ".NET",
}


def _pretty(skill: str) -> str:
    key = skill.strip().lower()
    if key in _DISPLAY:
        return _DISPLAY[key]
    if key.isalpha() and len(key) <= 3:
        return key.upper()  # aws, sql, gcp, etl, api
    return " ".join(w[:1].upper() + w[1:] for w in skill.split(" "))


def _join(items: list[str], limit: int = 4) -> str:
    shown = [_pretty(i) for i in items[:limit]]
    if not shown:
        return ""
    if len(shown) == 1:
        return shown[0]
    text = ", ".join(shown[:-1]) + f" and {shown[-1]}"
    if len(items) > limit:
        text += f" (+{len(items) - limit} more)"
    return text


def _split_by_priority(skills: list[str], priorities: dict[str, str]) -> tuple[list[str], list[str]]:
    required = [s for s in skills if priorities.get(s) == "required"]
    other = [s for s in skills if priorities.get(s) != "required"]
    return required, other


def _level(years: int) -> str:
    if years <= 0:
        return "unknown"
    if years < 2:
        return "junior"
    if years < 5:
        return "mid"
    return "senior"


def _verdict(overall: float) -> str:
    if overall >= 75:
        return "Strong match"
    if overall >= 60:
        return "Good match with gaps to close"
    if overall >= 45:
        return "Partial match"
    return "Weak match for this role"


def _interview_questions(
    matching_required: list[str],
    matching_other: list[str],
    missing_required: list[str],
    missing_other: list[str],
    level: str,
) -> list[str]:
    questions: list[str] = []
    templates = (
        "Walk us through a project where you used {skill}: what did you build, "
        "what trade-offs did you make, and how did you know it worked?",
        "What is the hardest problem you have solved with {skill}, and what would "
        "you do differently next time?",
    )
    for template, skill in zip(templates, (matching_required + matching_other)[:2], strict=False):
        questions.append(template.format(skill=_pretty(skill)))
    for skill in missing_required[:1]:
        questions.append(
            f"This role needs {_pretty(skill)}. How have you worked with it, or how would "
            f"you get productive with it in your first month?"
        )
    questions.append(
        "Tell me about a time you improved the performance or reliability of something "
        "you owned. How did you measure the result?"
    )
    if level == "senior":
        questions.append(
            "Describe a time you mentored a teammate or led a technical decision your "
            "team disagreed with. What happened?"
        )
    gap = (missing_required + missing_other)[:1]
    if gap:
        questions.append(
            f"Imagine your first project here depends on {_pretty(gap[0])}, which is new to you. "
            f"What would you do in your first two weeks?"
        )
    else:
        questions.append(
            "Tell me about the hardest bug or outage you have dealt with. What was the "
            "root cause, and what did you change afterwards?"
        )
    return questions[:5]


def build_rule_based_evaluation(
    *,
    matching: list[str],
    missing: list[str],
    priorities: dict[str, str],
    signal: dict[str, Any],
    section_scores: dict[str, float] | None,
    experience: dict[str, Any] | None,
    fit_overall: float,
    ats_top_issues: list[str] | None,
) -> LLMEvaluationPublic:
    """The AI sections' shape, filled from the deterministic analysis."""
    matching_required, matching_other = _split_by_priority(matching, priorities)
    missing_required, missing_other = _split_by_priority(missing, priorities)
    weak = list(signal.get("weak_phrases_found") or [])
    strong = list(signal.get("strong_verbs_found") or [])
    quantified = int(signal.get("quantified_sentences") or 0)
    buzzwords = list(signal.get("buzzwords_found") or [])
    sections = section_scores or {}
    exp = experience or {}
    years = int(exp.get("detected_years") or 0)
    required_years = int(exp.get("required_years") or 0)
    level = exp.get("level") or _level(years)

    # ── Top improvements: the biggest gaps first ─────────────────────────────
    improvements: list[str] = []
    if missing_required:
        improvements.append(
            f"SKILLS: Add {_join(missing_required)} if you have used "
            f"{'it' if len(missing_required) == 1 else 'them'} — the posting lists "
            f"{'it as a requirement' if len(missing_required) == 1 else 'them as requirements'}, "
            f"and a recruiter screens on those first."
        )
    if weak:
        phrase = weak[0]
        better = STRONGER.get(phrase)
        hint = f" (e.g. start with “{better}”)" if better else ""
        improvements.append(
            f"EXPERIENCE: Replace “{phrase}” with what you actually did and its result{hint}."
        )
    if quantified < 3:
        improvements.append(
            f"EXPERIENCE: Add numbers to more bullets — team size, users, % improved, time "
            f"saved. Only {quantified} line{'s' if quantified != 1 else ''} currently has one."
        )
    if required_years and years < required_years:
        improvements.append(
            f"SUMMARY: The posting asks for {required_years}+ years and {years} were found. "
            f"Make every relevant role and its dates easy to find."
        )
    if missing_other:
        improvements.append(
            f"PROJECTS: Show {_join(missing_other, 3)} in a project — the posting lists "
            f"{'it' if len(missing_other) == 1 else 'them'} as a plus."
        )
    if matching_required or matching:
        improvements.append(
            f"SUMMARY: Lead with your strongest matches for this role: "
            f"{_join(matching_required or matching, 3)}."
        )
    for issue in (ats_top_issues or [])[:1]:
        improvements.append(f"FORMAT: {issue}")
    improvements = improvements[:5]

    # ── Section feedback ─────────────────────────────────────────────────────
    def score(name: str) -> float:
        return float(sections.get(name) or 0)

    experience_fb = (
        f"{quantified} quantified line{'s' if quantified != 1 else ''}"
        + (f", strong verbs such as {_join(strong, 3)}" if strong else "")
        + (f"; weak phrasing to replace: {_join(weak, 3)}." if weak else ".")
    )
    skills_fb = (
        f"Covers {len(matching)} of the {len(matching) + len(missing)} skills the posting names."
        + (f" Missing requirements: {_join(missing_required)}." if missing_required else "")
    )
    projects_fb = (
        "Projects are a good place to show the posting's preferred skills"
        + (f" ({_join(missing_other, 3)})." if missing_other else ".")
        + (" This section is thin — add one with a clear outcome." if score("projects") < 50 else "")
    )
    summary_fb = (
        "Open with your years of experience and the 3–4 skills this posting cares about most"
        + (f": {_join(matching_required or matching, 4)}." if (matching_required or matching) else ".")
    )

    # ── Reasoning, strengths, verdict ────────────────────────────────────────
    total = len(matching) + len(missing)
    reasoning = [f"Overall match {fit_overall:.0f}/100."]
    if total:
        reasoning.append(f"The resume covers {len(matching)} of {total} skills the posting names.")
    if missing_required:
        reasoning.append(f"Required but not found: {_join(missing_required)}.")
    elif missing:
        reasoning.append("Every stated requirement is covered; only nice-to-haves are missing.")
    if required_years:
        meets = "meets" if years >= required_years else "falls short of"
        reasoning.append(f"{years} years of experience {meets} the {required_years}+ asked for.")

    strengths: list[str] = []
    if matching_required:
        strengths.append(f"Covers required skills: {_join(matching_required)}.")
    elif matching:
        strengths.append(f"Relevant skills for this role: {_join(matching)}.")
    if quantified >= 2:
        strengths.append(f"{quantified} bullets show measurable results.")
    if strong:
        strengths.append(f"Uses strong action verbs: {_join(strong, 4)}.")
    if required_years and years >= required_years:
        strengths.append(f"{years} years of experience meets the requirement.")

    return LLMEvaluationPublic(
        experience_level=level,
        years_detected=f"{years} years" if years else "unknown",
        keyword_analysis={
            "present": matching,
            "missing_critical": missing_required,
            "missing_recommended": missing_other,
        },
        cliches_found=buzzwords,
        quantified_achievements=quantified,
        section_feedback={
            "experience": experience_fb,
            "skills": skills_fb,
            "projects": projects_fb,
            "summary": summary_fb,
        },
        top_improvements=improvements,
        job_match_reasoning=" ".join(reasoning),
        interview_questions=_interview_questions(
            matching_required, matching_other, missing_required, missing_other, level
        ),
        resume_strengths=strengths,
        fit_verdict=_verdict(fit_overall),
    )


# ── AI Coach fallbacks ────────────────────────────────────────────────────────

def rule_based_bullets(weak_phrases: list[str], resume_text: str) -> str:
    """Rewrite the resume's own weak lines by swapping the opener; nothing added."""
    lines = [ln.strip(" -•●▪*\t") for ln in resume_text.splitlines()]
    rewrites: list[str] = []
    advice: list[str] = []
    phrases = sorted(set(weak_phrases) | {p for p in WEAK_PHRASES if p in STRONGER}, key=len, reverse=True)
    for line in lines:
        low = line.lower()
        for phrase in phrases:
            if phrase in low and phrase in STRONGER:
                start = low.index(phrase)
                rest = line[start + len(phrase):].strip(" ,")
                rewritten = f"{STRONGER[phrase]} {rest}".strip()
                rewritten = rewritten[0].upper() + rewritten[1:]
                if not _NUMBER.search(rewritten):
                    rewritten += " — add the result: what changed, and by how much?"
                rewrites.append(f"• {rewritten}")
                break
        if len(rewrites) == 4:
            break
    for phrase in weak_phrases:
        if phrase not in STRONGER:
            advice.append(f"“{phrase}” — show it through a result instead of stating it.")
    if not rewrites and not advice:
        return "No weak phrases detected — your bullet points already use strong action language."
    out = "\n".join(rewrites)
    if advice:
        out += ("\n\n" if out else "") + "\n".join(f"• {a}" for a in advice[:3])
    out += (
        "\n\n**Key change:** Swapped vague openers for what you did. Only your own words "
        "are used — add the real numbers where marked."
    )
    return out


def rule_based_roadmap(missing_skills: list[str]) -> str:
    """A four-week plan over the real gaps, in the order the analysis ranked them."""
    if not missing_skills:
        return "No skill gaps detected for this role — your resume already covers what it asks for."
    gaps = [_pretty(g) for g in missing_skills[:3]]
    weeks = [
        ("Foundation", gaps[0], f"Learn the core concepts of {gaps[0]} and complete one official tutorial end to end."),
    ]
    if len(gaps) > 1:
        weeks.append(("Application", gaps[1], f"Use {gaps[1]} in a small working example you can show."))
    if len(gaps) > 2:
        weeks.append(("Advanced", gaps[2], f"Combine {gaps[2]} with what you built in the earlier weeks."))
    while len(weeks) < 3:
        weeks.append(("Deepen", gaps[0], f"Go past the basics of {gaps[0]}: one real-world pattern and its trade-offs."))

    parts = []
    for i, (stage, skill, goal) in enumerate(weeks, start=1):
        parts.append(
            f"**Week {i} — {stage}: {skill}**\n"
            f"Goal: {goal}\n"
            f"Resource: The official {skill} documentation; search “{skill} tutorial”.\n"
            f"Daily action: 45 minutes of hands-on practice with {skill}, noting one thing learned."
        )
    parts.append(
        "**Week 4 — Portfolio Project**\n"
        f"Build: A small project that uses {_join(gaps, 3)} together, with a README.\n"
        f"Outcome: Add it to your resume's Projects section, naming {_join(gaps, 3)}."
    )
    return "\n\n".join(parts)
