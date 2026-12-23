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
    out = rule_based_bullets(["worked on"], "EXPERIENCE\n- Worked on the billing service for the payments team")
    assert "Built the billing service for the payments team — add the result" in out


def test_bullets_are_given_even_without_weak_phrases():
    resume = (
        "EXPERIENCE\n"
        "- Designed the refunds service in FastAPI, processing 1.2M transactions a month\n"
        "- Led the migration of 6 services to Kubernetes on AWS\n"
        "- Built the merchant dashboard used by marketing and sales teams daily\n"
    )
    out = rule_based_bullets([], resume, "Backend engineer: FastAPI, Kubernetes, AWS")
    assert out.count("• ") == 3
    assert out.index("refunds") < out.index("merchant dashboard")  # most relevant first
    assert "Picked your four bullets most relevant" in out


def test_unreadable_resume_still_gets_guidance():
    assert "• Start each bullet" in rule_based_bullets([], "", "")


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


def test_a_weak_opener_before_a_verb_becomes_that_verb():
    out = rule_based_bullets(["responsible for"], "EXPERIENCE\n- Responsible for writing REST APIs for the student profile page")
    assert "• Wrote REST APIs for the student profile page" in out


def _eval(seed, overall=72.0):
    from services.rule_insights import build_rule_based_evaluation
    return build_rule_based_evaluation(
        matching=["python", "fastapi", "docker"], missing=["kubernetes"],
        priorities={"python": "required", "kubernetes": "required"},
        signal={"weak_phrases_found": ["worked on"], "strong_verbs_found": ["built"], "quantified_sentences": 1},
        section_scores={}, experience={"detected_years": 4, "required_years": 3},
        fit_overall=overall, ats_top_issues=[], seed=seed,
    )


def test_same_resume_and_job_read_the_same_every_time():
    assert _eval("resume A\x1fjob A") == _eval("resume A\x1fjob A")


def test_different_resumes_are_phrased_differently():
    texts = {_eval(f"resume {i}\x1fjob").job_match_reasoning for i in range(12)}
    assert len(texts) >= 4


def test_every_phrasing_still_states_the_facts():
    for i in range(30):
        e = _eval(f"r{i}")
        assert "72/100" in e.job_match_reasoning
        assert "Kubernetes" in e.job_match_reasoning
        assert len(e.interview_questions) == 5 and len(set(e.interview_questions)) == 5
