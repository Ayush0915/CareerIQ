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

import hashlib
import random
import re
from typing import Any

from models.schemas import LLMEvaluationPublic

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
    if key in {"git", "go", "vue", "dbt", "jira"}:
        return {"git": "Git", "go": "Go", "vue": "Vue", "dbt": "dbt", "jira": "Jira"}[key]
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


def _rng(*parts: str) -> random.Random:
    """A generator seeded by the inputs: the same resume and job always read the same.

    Phrasing is varied across resumes so two analyses do not read word for
    word alike, but uploading the same pair twice must give the same answer.
    """
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8", "ignore")).hexdigest()
    return random.Random(int(digest[:16], 16))


def _band(overall: float) -> str:
    return "strong" if overall >= 75 else "good" if overall >= 60 else "partial" if overall >= 45 else "weak"


_VERDICTS = {
    "strong": ("Strong match", "Strong fit for this role", "Well matched to this posting"),
    "good": ("Good match with gaps to close", "Good fit, a few gaps", "Solid match with room to improve"),
    "partial": ("Partial match", "Partial fit — gaps to address", "Some overlap, notable gaps"),
    "weak": ("Weak match for this role", "Low fit for this posting", "Significant gaps for this role"),
}

_OPENERS = (
    "Overall match {s}/100.",
    "This resume scores {s}/100 against the posting.",
    "Fit score: {s}/100.",
    "Against this job description the resume lands at {s}/100.",
    "The match comes out at {s}/100.",
)
_COVERAGE = (
    "It covers {m} of the {t} skills the posting names.",
    "{m} of the {t} skills the job lists appear on the resume.",
    "Skill coverage is {m} of {t}.",
    "Of the {t} skills named in the posting, {m} are on the resume.",
)
_MISSING_REQ = (
    "Required but not found: {x}.",
    "The posting requires {x}, which the resume does not show.",
    "Missing requirements: {x}.",
    "{x} {is_are} listed as required and not yet on the resume.",
)
_ONLY_NICE = (
    "Every stated requirement is covered; only nice-to-haves are missing.",
    "All the hard requirements are met — the remaining gaps are preferred skills.",
    "Nothing required is missing; only the extras are.",
)
_EXP_MEETS = (
    "{y} years of experience meets the {r}+ asked for.",
    "With {y} years, the experience requirement ({r}+) is met.",
    "Experience ({y} years) clears the {r}+ year bar.",
)
_EXP_SHORT = (
    "{y} years of experience falls short of the {r}+ asked for.",
    "The role asks for {r}+ years; {y} were found.",
    "Experience ({y} years) is below the {r}+ year bar.",
)
_CLOSERS = {
    "strong": (
        "The fastest win is making the strongest matches impossible to miss in the summary and top bullets.",
        "Small polish — sharper numbers and the posting's own terms — is all this needs.",
    ),
    "good": (
        "Closing the remaining gaps, even through a side project, would move this into strong-match territory.",
        "Tightening the bullets around this job's requirements would lift the score further.",
    ),
    "partial": (
        "Closing the required gaps first would move this score the most.",
        "A version of the resume aimed at this role, leading with the overlapping skills, would help most.",
    ),
    "weak": (
        "This would need a clearly targeted version of the resume to compete for the role.",
        "The overlap is thin; a resume built around transferable work would read better for this job.",
    ),
}

_QUESTION_MATCHED = (
    "Walk us through a project where you used {k}: what did you build, what trade-offs did you make, and how did you know it worked?",
    "What is the hardest problem you have solved with {k}, and what would you do differently next time?",
    "How would you explain your experience with {k} to someone new to the team?",
    "Tell me about a time {k} did not behave the way you expected. How did you find the cause?",
    "Which parts of {k} do you know deeply, and where would you still look things up?",
)
_QUESTION_MISSING = (
    "This role needs {k}. How have you worked with it, or how would you get productive with it in your first month?",
    "We use {k} every day. What is your plan to come up to speed with it?",
    "How does {k} relate to tools you already know, and what would you learn first?",
)
_QUESTION_BEHAVIOURAL = (
    "Tell me about a time you improved the performance or reliability of something you owned. How did you measure the result?",
    "Describe a project that did not go to plan. What did you change, and what did you learn?",
    "Tell me about the hardest bug or outage you have dealt with. What was the root cause?",
    "Give an example of a time you had to deliver under a tight deadline. What did you cut, and why?",
)
_QUESTION_LEADERSHIP = (
    "Describe a time you mentored a teammate or led a technical decision your team disagreed with. What happened?",
    "Tell me about a time you had to push back on a stakeholder. How did you handle it?",
    "How have you helped a team improve the way it works — reviews, testing, releases?",
)
_QUESTION_SITUATIONAL = (
    "Imagine your first project here depends on {k}, which is new to you. What would you do in your first two weeks?",
    "Suppose a release built on {k} fails in production on your first week. What would you do first?",
    "Imagine you are asked to estimate a feature that needs {k}. How would you approach it?",
)


def _verdict(overall: float, rng: random.Random | None = None, gaps: bool = True) -> str:
    band = _band(overall)
    if band == "good" and not gaps:
        return (rng or random.Random(0)).choice(("Good match", "Good fit for this role", "Solid match"))
    options = _VERDICTS[band]
    return (rng or random.Random(0)).choice(options) if rng else options[0]


def _interview_questions(
    matching_required: list[str],
    matching_other: list[str],
    missing_required: list[str],
    missing_other: list[str],
    level: str,
    rng: random.Random | None = None,
) -> list[str]:
    rng = rng or random.Random(0)
    questions: list[str] = []
    matched = (matching_required + matching_other)[:2]
    for template, skill in zip(rng.sample(_QUESTION_MATCHED, len(matched)), matched, strict=False):
        questions.append(template.format(k=_pretty(skill)))
    for skill in missing_required[:1]:
        questions.append(rng.choice(_QUESTION_MISSING).format(k=_pretty(skill)))
    questions.append(rng.choice(_QUESTION_BEHAVIOURAL))
    if level == "senior":
        questions.append(rng.choice(_QUESTION_LEADERSHIP))
    gap = (missing_required + missing_other)[:1]
    if gap:
        questions.append(rng.choice(_QUESTION_SITUATIONAL).format(k=_pretty(gap[0])))
    # Top up to five from the general pools, never repeating a question.
    extras = [q for q in (*_QUESTION_BEHAVIOURAL, *_QUESTION_LEADERSHIP) if q not in questions]
    rng.shuffle(extras)
    questions.extend(extras[: max(0, 5 - len(questions))])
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
    seed: str = "",
) -> LLMEvaluationPublic:
    """The AI sections' shape, filled from the deterministic analysis.

    ``seed`` is the resume and job text: it picks among the phrasings, so
    different resumes read differently and the same pair reads the same.
    """
    rng = _rng(seed or " ".join(sorted(matching + missing)))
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
    band = _band(fit_overall)
    one = len(missing_required) == 1

    # ── Top improvements: the biggest gaps first ─────────────────────────────
    improvements: list[str] = []
    if missing_required:
        x = _join(missing_required)
        improvements.append(rng.choice((
            f"SKILLS: Add {x} if you have used {'it' if one else 'them'} — the posting lists "
            f"{'it as a requirement' if one else 'them as requirements'}, and a recruiter screens on those first.",
            f"SKILLS: Name {x} explicitly if {'it is' if one else 'they are'} part of your experience — "
            f"{'it is a stated requirement' if one else 'they are stated requirements'}.",
            f"SKILLS: The posting requires {x}; if you have used {'it' if one else 'them'}, say so in Skills "
            f"and in the bullet where you did.",
        )))
    if weak:
        phrase = weak[0]
        better = STRONGER.get(phrase)
        hint = f" (e.g. start with “{better}”)" if better else ""
        improvements.append(rng.choice((
            f"EXPERIENCE: Replace “{phrase}” with what you actually did and its result{hint}.",
            f"EXPERIENCE: “{phrase}” describes a duty, not an outcome — rewrite it around what changed{hint}.",
        )))
    if quantified < 3:
        plural = "s" if quantified != 1 else ""
        improvements.append(rng.choice((
            f"EXPERIENCE: Add numbers to more bullets — team size, users, % improved, time saved. "
            f"Only {quantified} line{plural} currently has one.",
            f"EXPERIENCE: Only {quantified} bullet{plural} {'is' if quantified == 1 else 'are'} quantified; "
            f"add scale or impact (users, %, hours, money) to the rest.",
        )))
    if required_years and years < required_years:
        improvements.append(
            f"SUMMARY: The posting asks for {required_years}+ years and {years} were found. "
            f"Make every relevant role and its dates easy to find."
        )
    if missing_other:
        x = _join(missing_other, 3)
        improvements.append(rng.choice((
            f"PROJECTS: Show {x} in a project — the posting lists {'it' if len(missing_other) == 1 else 'them'} as a plus.",
            f"PROJECTS: A small project using {x} would cover the posting's preferred skills.",
        )))
    if matching_required or matching:
        x = _join(matching_required or matching, 3)
        improvements.append(rng.choice((
            f"SUMMARY: Lead with your strongest matches for this role: {x}.",
            f"SUMMARY: Open with {x} — they are what this posting looks for first.",
            f"SUMMARY: Put {x} in the first two lines, where a recruiter's skim lands.",
        )))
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
    reasoning = [rng.choice(_OPENERS).format(s=f"{fit_overall:.0f}")]
    if total:
        reasoning.append(rng.choice(_COVERAGE).format(m=len(matching), t=total))
    if missing_required:
        reasoning.append(rng.choice(_MISSING_REQ).format(
            x=_join(missing_required), is_are="is" if one else "are"))
    elif missing:
        reasoning.append(rng.choice(_ONLY_NICE))
    if required_years:
        pool = _EXP_MEETS if years >= required_years else _EXP_SHORT
        reasoning.append(rng.choice(pool).format(y=years, r=required_years))
    reasoning.append(rng.choice(_CLOSERS[band]))

    strengths: list[str] = []
    if matching_required:
        strengths.append(rng.choice((
            f"Covers required skills: {_join(matching_required)}.",
            f"Hits the core requirements — {_join(matching_required)}.",
        )))
    elif matching:
        strengths.append(f"Relevant skills for this role: {_join(matching)}.")
    if quantified >= 2:
        strengths.append(rng.choice((
            f"{quantified} bullets show measurable results.",
            f"Backs claims with numbers in {quantified} bullets.",
        )))
    if strong:
        strengths.append(rng.choice((
            f"Uses strong action verbs: {_join(strong, 4)}.",
            f"Bullets lead with action — {_join(strong, 4)}.",
        )))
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
            matching_required, matching_other, missing_required, missing_other, level, rng
        ),
        resume_strengths=strengths,
        fit_verdict=_verdict(fit_overall, rng, gaps=bool(missing)),
    )


# ── AI Coach fallbacks ────────────────────────────────────────────────────────

_YEAR_RANGE = re.compile(r"\b(19|20)\d{2}\b.*\b((19|20)\d{2}|present|current|now)\b", re.I)
_WORD = re.compile(r"[a-z][a-z0-9+#./-]*", re.I)
# Filler that adds length but no information; removing it is a safe edit.
_FILLER = (
    (re.compile(r"\bsuccessfully\s+", re.I), ""),
    (re.compile(r"\bin order to\b", re.I), "to"),
    (re.compile(r"\butiliz(?:ed|ing)\b", re.I), "used"),
    (re.compile(r"\bvarious\s+", re.I), ""),
    (re.compile(r"\s{2,}"), " "),
)


def candidate_bullets(resume_text: str, job_description: str = "", limit: int = 8) -> list[str]:
    """The resume's own experience and project bullets, most JD-relevant first.

    Read from the Experience and Projects sections, with wrapped lines rejoined
    and role/date header lines left out. Shared by the AI rewriter (so it sees
    the bullets rather than the first 900 characters of the document, which on
    a two-page resume is mostly contact details and a skills list) and by the
    rule-based fallback.
    """
    from services.signal_noise_analyzer import _extract_experience_sections, _split_sentences

    units = _split_sentences(_extract_experience_sections(resume_text))
    bullets = [
        u.rstrip(" .;")
        for u in units
        if 35 <= len(u) <= 320 and not (_YEAR_RANGE.search(u) and len(u) < 110) and "|" not in u
    ]
    if not bullets:
        return []
    jd_words = {w.lower() for w in _WORD.findall(job_description) if len(w) > 2}

    def relevance(line: str) -> tuple[int, int]:
        words = {w.lower() for w in _WORD.findall(line)}
        return (len(words & jd_words), 1 if _NUMBER.search(line) else 0)

    seen: set[str] = set()
    ranked = []
    for line in sorted(bullets, key=relevance, reverse=True):
        key = line.lower()
        if key not in seen:
            seen.add(key)
            ranked.append(line)
    return ranked[:limit]


# "Responsible for writing X" reads best as "Wrote X", not "Owned writing X".
_GERUND_TO_PAST = {
    "writing": "Wrote", "building": "Built", "developing": "Developed", "designing": "Designed",
    "maintaining": "Maintained", "managing": "Managed", "testing": "Tested", "creating": "Created",
    "implementing": "Implemented", "handling": "Handled", "leading": "Led", "running": "Ran",
    "improving": "Improved", "migrating": "Migrated", "deploying": "Deployed", "analysing": "Analysed",
    "analyzing": "Analyzed", "coordinating": "Coordinated", "preparing": "Prepared", "setting": "Set",
}


def _tighten(line: str) -> str:
    """Swap a weak opener and drop filler. Every fact stays the candidate's own."""
    low = line.lower()
    for phrase in sorted(STRONGER, key=len, reverse=True):
        if low.startswith(phrase) or f" {phrase} " in f" {low[: len(phrase) + 12]} ":
            start = low.index(phrase)
            rest = line[start + len(phrase):].strip(" ,")
            first, _, tail = rest.partition(" ")
            if first.lower() in _GERUND_TO_PAST:
                line = f"{_GERUND_TO_PAST[first.lower()]} {tail}"
            else:
                line = f"{STRONGER[phrase]} {rest}"
            break
    for pattern, repl in _FILLER:
        line = pattern.sub(repl, line)
    line = line.strip()
    return line[:1].upper() + line[1:]


def rule_based_bullets(weak_phrases: list[str], resume_text: str, job_description: str = "") -> str:
    """Four of the resume's own bullets, tightened for this job. Always returns bullets.

    Weak openers are replaced ("Responsible for X" becomes "Owned X"), filler
    is cut, and a bullet without a number is marked for one rather than given
    an invented figure. When the resume has no weak phrasing, the four bullets
    most relevant to the job are chosen and tightened instead.
    """
    picked = candidate_bullets(resume_text, job_description, limit=8)
    weak_first = sorted(
        picked, key=lambda b: not any(p in b.lower() for p in (*weak_phrases, *STRONGER)),
    )[:4]
    rewrites = []
    for line in weak_first:
        out = _tighten(line)
        if not _NUMBER.search(out):
            out += " — add the result: what changed, and by how much?"
        rewrites.append(f"• {out}")

    advice = [
        f"• “{phrase}” — show it through a result instead of stating it."
        for phrase in weak_phrases
        if phrase not in STRONGER
    ][:2]

    if not rewrites:
        # No bullet lines could be read (an image-only or unusual layout).
        # Still give something to act on, built from the job description.
        return (
            "• Start each bullet with what you did: Built, Led, Designed, Cut, Shipped.\n"
            "• Follow it with the tool or system, using this job's terms where they are true for you.\n"
            "• End with the result as a number: users, %, time saved, money, scale.\n"
            "• Keep each bullet to one line of about 20 words.\n\n"
            "**Key change:** The bullets in this resume could not be read, so these are the rules "
            "to rewrite them by."
        )

    key = (
        "Swapped vague openers for what you did and cut filler."
        if any(p in " ".join(weak_first).lower() for p in (*weak_phrases, *STRONGER))
        else "Picked your four bullets most relevant to this job and tightened them."
    )
    return (
        "\n".join(rewrites + advice)
        + f"\n\n**Key change:** {key} Only your own facts are used — add real numbers where marked."
    )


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
