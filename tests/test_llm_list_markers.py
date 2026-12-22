"""Leftover list markers from the model are stripped before the UI sees them."""

import pytest
from models.schemas import LLMEvaluationPublic


def _evaluation(**lists) -> LLMEvaluationPublic:
    base = {
        "experience_level": "mid",
        "years_detected": "4 years",
        "keyword_analysis": {"present": [], "missing_critical": [], "missing_recommended": []},
        "cliches_found": [],
        "quantified_achievements": 0,
        "section_feedback": {"experience": "", "skills": "", "projects": "", "summary": ""},
        "top_improvements": [],
        "job_match_reasoning": "",
        "interview_questions": [],
        "resume_strengths": [],
        "fit_verdict": "",
    }
    return LLMEvaluationPublic(**{**base, **lists})


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("/SUMMARY: Rewrite the summary", "SUMMARY: Rewrite the summary"),
        ("- Add Kubernetes", "Add Kubernetes"),
        (": Add Kubernetes to SKILLS", "Add Kubernetes to SKILLS"),
        ("2. Add CI/CD", "Add CI/CD"),
        ("• Led a team", "Led a team"),
        ("SKILLS: add Kubernetes", "SKILLS: add Kubernetes"),
        ("experience: Rewrite the bullets", "EXPERIENCE: Rewrite the bullets"),
        ("Projects : Add a second one", "PROJECTS: Add a second one"),
        ("Skills matter here: add them", "Skills matter here: add them"),
        ("2.5x faster builds", "2.5x faster builds"),
        ("24/7 on-call rota", "24/7 on-call rota"),
        (".NET migration", ".NET migration"),
    ],
)
def test_marker_is_stripped_and_content_is_not(raw, shown):
    assert _evaluation(top_improvements=[raw]).top_improvements == [shown]


def test_items_left_empty_are_dropped():
    assert _evaluation(interview_questions=["-", "  ", "Why FastAPI?"]).interview_questions == ["Why FastAPI?"]
