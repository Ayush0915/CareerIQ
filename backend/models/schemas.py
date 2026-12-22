import re
from typing import Any

from pydantic import BaseModel, field_validator

# Free models sometimes start list items with their own bullet, number or a
# stray slash or colon ("/SUMMARY: ...", ": Add ...", "- Add ...", "2. Add ..."). The UI numbers the
# items itself, so the leftover marker was shown to the user verbatim.
_LIST_MARKER = re.compile(r"^\s*(?:[/\\*\-•·>:]+|\d{1,2}[.)](?=\s))\s*")
# The prompt asks each improvement to name its section; the model writes it as
# "EXPERIENCE:" on one run and "experience:" on the next. Shown one way.
_SECTION_PREFIX = re.compile(
    r"^(summary|experience|skills|projects|education|certifications)\s*:", re.I
)


class TopMatch(BaseModel):
    sentence: str
    score: float


class SkillGapAnalysis(BaseModel):
    critical:  list[str]
    important: list[str]
    optional:  list[str]


class SignalNoiseResult(BaseModel):
    clarity_score:            float
    weak_phrases_found:       list[str]
    strong_verbs_found:       list[str]
    quantified_sentences:     int
    passive_voice_count:      int = 0
    buzzwords_found:          list[str] = []
    total_sentences_analyzed: int = 0


class KeywordAnalysis(BaseModel):
    present:               list[str]
    missing_critical:      list[str]
    missing_recommended:   list[str]


class ExperienceInfo(BaseModel):
    detected_years:    int
    required_years:    int
    level:             str
    meets_requirement: bool
    gap_years:         int
    # Set when the resume had no recognisable Experience section, so the years
    # were counted across the whole document and may include education dates.
    # Defaults to False so existing callers constructing this model still work.
    low_confidence:    bool = False


class SectionFeedback(BaseModel):
    """Typed rather than Dict[str, str].

    Strict JSON-schema mode cannot express an open-ended map, and naming the
    sections also tells the model exactly which ones to comment on.
    """
    experience: str
    skills:     str
    projects:   str
    summary:    str


class LLMEvaluationPublic(BaseModel):
    """The part of the model's judgement the user is shown.

    Five fields were removed here because each restated a number the
    deterministic pipeline already produces, and the two never agreed:
    ``ats_compatibility`` against ``ATSSimulation.overall_ats_score``,
    ``readability_score`` and ``passive_voice_count`` against
    ``SignalNoiseResult``, ``section_scores`` against the response's own
    ``section_scores``, and ``grammar_issues`` against the weak-phrase pass.
    Two disagreeing numbers on one screen cannot both be right, and the LLM's
    was the one with nothing to validate it against.
    """
    experience_level:        str
    years_detected:          str
    keyword_analysis:        KeywordAnalysis
    cliches_found:           list[str]
    quantified_achievements: int
    section_feedback:        SectionFeedback
    top_improvements:        list[str]
    job_match_reasoning:     str
    interview_questions:     list[str]
    resume_strengths:        list[str]
    fit_verdict:             str

    @field_validator("top_improvements", "interview_questions", "resume_strengths", "cliches_found")
    @classmethod
    def _strip_list_markers(cls, items: list[str]) -> list[str]:
        cleaned = (_LIST_MARKER.sub("", item, count=1).strip() for item in items)
        return [
            _SECTION_PREFIX.sub(lambda m: m.group(1).upper() + ":", item, count=1)
            for item in cleaned
            if item
        ]


class LLMEvaluation(LLMEvaluationPublic):
    """What the provider is asked to return.

    ``overall_score`` is retained for the evaluation harness only: it is what
    ranks candidate models by Spearman against the human relevance grades
    (see ``evals/llm_score.py``). It is deliberately absent from
    :class:`AnalysisResponse` — the number a user sees comes from
    ``compute_fit`` and nothing else.
    """
    overall_score:           float

    def public(self) -> LLMEvaluationPublic:
        """Drop the eval-only score before the result leaves the process."""
        return LLMEvaluationPublic(**self.model_dump(exclude={"overall_score"}))


class SkillMentionInfo(BaseModel):
    """One sentence in the resume that names a skill, as the candidate wrote it."""
    section:    str
    sentence:   str
    quantified: bool = False


class SkillEvidenceInfo(BaseModel):
    """Why a skill scored what it did.

    The product's central claim is that evidence beats assertion, which is only
    checkable if the evidence is shown. `mentions` are the candidate's own
    sentences, unparaphrased, so the working can be compared against the resume.
    """
    weight:       float
    sections:     list[str] = []
    quantified:   bool = False
    demonstrated: bool = False
    mentions:     list[SkillMentionInfo] = []
    # The most recent year this skill appears against in Experience, and what
    # that age is worth. Null when the resume gives no date to reason from.
    last_used:          int | None = None
    recency_multiplier: float = 1.0


class SkillAgentInfo(BaseModel):
    """What the extraction agent claimed, and how much of it stood up.

    ``fabrication_rate`` is the share of claimed skills whose supporting quote
    could not be found in the resume. It is measurable without a human reading
    anything, which makes it the number worth comparing models on.
    """
    called:           bool = False
    failed:           bool = False
    verified_count:   int = 0
    rejected_count:   int = 0
    fabrication_rate: float = 0.0
    rejected:         list[dict] = []


class CalibrationInfo(BaseModel):
    """What happened to independently labelled resumes that scored in this band.

    ``informative`` is false when the band's confidence interval overlaps the
    rate across all resumes — that is, when the band predicts nothing. Most
    bands are in that state, and saying so is the point of shipping this.
    """
    band_low:       int
    band_high:      int
    good_fit_rate:  float
    ci_low:         float
    ci_high:        float
    sample_size:    int
    base_rate:      float
    informative:    bool
    documents:      int


class WhatIfSuggestion(BaseModel):
    """Points gained by moving a listed skill into an experience bullet.

    Computed by re-running the scoring function, not estimated — so the number
    quoted is the number the score will read afterwards.
    """
    skill:            str
    current_weight:   float
    projected_weight: float
    gain:             float
    required_by_jd:   bool = False


class HiddenTextInfo(BaseModel):
    """Text present in the file that a reader cannot see.

    White-on-white, sub-4pt or off-page characters are dropped before anything
    is scored, so none of it reaches the skill extractor, the embeddings or the
    ATS simulation. This is the record of what was removed.
    """
    detected:           bool = False
    # False when the document could not be inspected character by character
    # (the pypdf fallback). No findings then means "not looked at", not "clean".
    inspected:          bool = True
    hidden_char_count:  int = 0
    visible_char_count: int = 0
    reasons:            dict[str, int] = {}
    samples:            list[str] = []
    injection_phrases:  list[str] = []
    hidden_text:        str = ""


class ATSCheckResult(BaseModel):
    score:    float
    note:     str
    evidence: dict[str, Any] | None = None


class ATSSimulation(BaseModel):
    overall_ats_score: float
    checks:            dict[str, Any]
    top_issues:        list[str]
    verdict:           str


class LevelFitInfo(BaseModel):
    detected_years:  int = 0
    required_years:  int = 0
    jd_seniority:    str = "unspecified"
    multiplier:      float = 1.0
    verdict:         str = "appropriate"
    note:            str = ""


class FitBreakdown(BaseModel):
    """The score the user sees, and what produced it."""
    overall:            float
    semantic:           float
    coverage:           float
    clarity:            float
    level:              LevelFitInfo
    evidence_ratio:     float = 1.0
    unsupported_skills: list[str] = []
    notes:              list[str] = []


class LLMStatus(BaseModel):
    """Why the AI half of the report is or is not there.

    A missing ``llm_evaluation`` used to be indistinguishable from an
    evaluation the model declined to give: the section simply was not in the
    payload, and the front end rendered nothing. Three different causes — no
    key configured, the daily allowance spent, a provider failure — all looked
    like the same blank space. This field is the difference between a bug the
    user reports and a state they understand.
    """

    available:     bool
    #: Machine-readable cause: ``quota_exhausted``, ``not_configured``,
    #: ``failed``, or None when the sections are present.
    reason:        str | None = None
    #: ISO-8601 UTC instant the allowance is expected back, when the provider
    #: reports one. Only ever set for ``quota_exhausted``.
    retry_at:      str | None = None
    retry_after_s: int | None = None
    #: True when the AI sections were filled by the rule-based fallback
    #: (services/rule_insights.py) because the model did not answer.
    fallback_used: bool = False
    #: One sentence, already phrased for a reader.
    message:       str = ""
    #: The model the evaluation was asked of. Sent so the UI can name it
    #: instead of carrying a hardcoded model name that goes stale the first
    #: time the chain is reconfigured.
    model:         str | None = None


class AnalysisResponse(BaseModel):
    # Core scores
    semantic_match_score:  float
    ats_keyword_score:     float
    # Skills
    resume_skills:   list[str]
    jd_skills:       list[str]
    matching_skills: list[str]
    missing_skills:  list[str]
    # Top sentence matches
    top_matches:     list[TopMatch]
    # Gap analysis
    skill_gap_analysis: SkillGapAnalysis
    # Gaps the posting states as requirements, separated from the long tail of
    # nice-to-haves — this is what a recruiter screens on first.
    missing_must_haves: list[str] = []
    # Each JD skill as "required" or "preferred", per services/jd_requirements.
    jd_skill_priorities: dict[str, str] = {}
    # Writing quality
    signal_noise: SignalNoiseResult
    total_skills_detected: int
    # AI-powered
    # The eval-only overall_score is excluded; see LLMEvaluation.
    llm_evaluation:   LLMEvaluationPublic | None = None
    experience_info:  ExperienceInfo | None = None
    section_scores:   dict[str, float] | None = None
    # New: ATS simulation
    ats_simulation:   ATSSimulation | None = None
    # Unified fit score — the same function the evaluation harness scores
    fit:              FitBreakdown | None = None
    # The extraction agent's claims and how many survived quote verification.
    skill_agent:      SkillAgentInfo | None = None
    # What happened to labelled resumes scoring in this band, where the data
    # supports saying anything at all.
    calibration:      CalibrationInfo | None = None
    # "What would this be worth?" for each skill that is listed but not shown.
    what_if:          list[WhatIfSuggestion] = []
    # The sentence behind each skill, for "why did I get this score?".
    skill_evidence:   dict[str, SkillEvidenceInfo] | None = None
    # Text a reader cannot see, removed before scoring.
    hidden_text:      HiddenTextInfo | None = None
    # Why the AI sections above are missing, when they are.
    llm_status:       LLMStatus | None = None
    # New: metadata
    contact_info:     dict[str, str] | None = None
    word_count:       int | None = None
    processing_time_s: float | None = None
    job_description:   str | None = ""
    resume_text:       str | None = ""
