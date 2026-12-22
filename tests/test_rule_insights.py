"""The AI sections are never empty: rule-based insights fill them from the analysis."""

from services.rule_insights import (
    build_rule_based_evaluation,
    rule_based_bullets,
    rule_based_roadmap,
)

PRIORITIES = {
    "python": "required", "aws": "required", "kubernetes": "required",
    "redis": "preferred", "ci/cd": "preferred",
}


def _evaluation(**overrides):
    args = dict(
        matching=["python", "aws", "redis"],
        missing=["kubernetes", "ci/cd"],
        priorities=PRIORITIES,
        signal={"weak_phrases_found": ["responsible for"], "strong_verbs_found": ["led", "built"],
                "quantified_sentences": 2, "buzzwords_found": []},
        section_scores={"projects": 30.0},
        experience={"detected_years": 4, "required_years": 2, "level": "mid"},
        fit_overall=72.4,
        ats_top_issues=["Resume too short — add more detail"],
    )
    args.update(overrides)
    return build_rule_based_evaluation(**args)


def test_every_ai_section_is_filled():
    ev = _evaluation()
    assert ev.top_improvements and ev.interview_questions and ev.resume_strengths
    assert ev.job_match_reasoning and ev.fit_verdict
    assert all(ev.section_feedback.model_dump().values())


def test_content_comes_from_this_analysis():
    ev = _evaluation()
    assert ev.keyword_analysis.missing_critical == ["kubernetes"]
    assert ev.keyword_analysis.missing_recommended == ["ci/cd"]
    assert "Kubernetes" in ev.top_improvements[0]
    assert "if you have used it" in ev.top_improvements[0]
    assert any("responsible for" in i for i in ev.top_improvements)
    assert any("Kubernetes" in q for q in ev.interview_questions)
    assert len(set(ev.interview_questions)) == len(ev.interview_questions)
    assert "72/100" in ev.job_match_reasoning
    assert "4 years" in ev.job_match_reasoning


def test_works_with_almost_nothing():
    ev = _evaluation(matching=[], missing=[], priorities={}, signal={}, section_scores=None,
                     experience=None, fit_overall=0.0, ats_top_issues=None)
    assert ev.interview_questions and ev.top_improvements
    assert ev.years_detected == "unknown"


def test_bullets_rewrite_the_resumes_own_lines():
    out = rule_based_bullets(
        ["responsible for"], "- Responsible for Redis caching layer, reducing latency by 35%"
    )
    assert "Owned Redis caching layer, reducing latency by 35%" in out
    assert "add the result" not in out.splitlines()[0]  # it already has a number


def test_bullets_ask_for_a_number_rather_than_invent_one():
    out = rule_based_bullets(["worked on"], "Worked on the billing service")
    assert "Built the billing service — add the result" in out


def test_roadmap_covers_the_real_gaps():
    out = rule_based_roadmap(["kubernetes", "ci/cd"])
    assert "Week 1 — Foundation: Kubernetes" in out
    assert "Week 2 — Application: CI/CD" in out
    assert "Week 4 — Portfolio Project" in out


async def test_analyze_fills_ai_sections_when_the_model_fails():
    """End to end: a model that never answers still yields a complete report."""
    import io
    import json
    from unittest.mock import patch

    import httpx
    from httpx import ASGITransport
    from main import app
    from test_analyze_does_not_block_loop import (
        JD_TEXT,
        MINIMAL_PDF,
        MOCK_PARSE_RESULT,
        _reset_limiter,
    )

    async def no_answer(*_a, **_k):
        return None

    _reset_limiter()
    with (
        patch("routers.analyze.parse_resume", return_value=MOCK_PARSE_RESULT),
        patch("routers.analyze.llm_master_evaluate", no_answer),
    ):
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/analyze",
                files={"file": ("resume.pdf", io.BytesIO(MINIMAL_PDF), "application/pdf")},
                data={"job_description": JD_TEXT},
                timeout=60.0,
            )

    events = [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]
    result = next(e["result"] for e in events if e.get("event") == "complete")
    assert result["llm_status"]["available"] is False
    assert result["llm_status"]["fallback_used"] is True
    ev = result["llm_evaluation"]
    assert ev["interview_questions"] and ev["top_improvements"] and ev["job_match_reasoning"]
