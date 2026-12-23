"""Regressions found in the pre-demo audit, one class per defect."""
import datetime

import pytest
from core.redact import redact
from fastapi.testclient import TestClient
from services import ai_coach
from services.date_ranges import find_date_ranges
from services.experience_detector import detect_experience
from services.section_parser import heading_section, parse_sections

TODAY = datetime.date(2026, 12, 22)


class TestHeadings:
    @pytest.mark.parametrize("line", [
        "- Built developer tools with Python",
        "Built developer tools with Python",
        "Taught at a college coding club",
        "Learned about distributed systems",
        "BSc Computer Science, University of Leeds, 2021",
        "Tools: Docker, Git",
    ])
    def test_ordinary_lines_do_not_open_a_section(self, line):
        assert heading_section(line) is None

    @pytest.mark.parametrize("line,section", [
        ("EXPERIENCE", "experience"), ("Work Experience:", "experience"),
        ("Professional Experience", "experience"), ("Internships", "experience"),
        ("Technical Skills", "skills"), ("Skills & Tools", "skills"),
        ("Academic Projects", "projects"), ("Project Experience", "projects"),
        ("Education & Certifications", "education"),
        ("Professional Summary", "summary"), ("| Experience |", "experience"),
        ("Achievements", "certifications"), ("ACADEMIC QUALIFICATIONS", "education"),
    ])
    def test_real_headings_do(self, line, section):
        assert heading_section(line) == section

    def test_the_bullets_after_it_stay_in_experience(self):
        text = "EXPERIENCE\n- Built developer tools with Python\n- Ran Kafka in production"
        assert parse_sections(text)["experience"].count("\n") == 1

    def test_a_short_inline_skills_line_keeps_its_content(self):
        assert parse_sections("Skills: Python, SQL")["skills"] == "Python, SQL"


class TestDates:
    @pytest.mark.parametrize("text,months", [
        ("Jan 2021 - Mar 2025", 51), ("01/2021 - 03/2025", 51),
        ("January 2021 \u2013 March 2025", 51), ("2021 \u2014 2025", 48),
        ("2021 - 2025", 48), ("Jul 2023 - Present", 42), ("2023 to present", 36),
        ("May - Aug 2024", 4), ("Jun 2025 - Aug 2025", 3), ("Sept 2022 - Sept 2023", 13),
    ])
    def test_formats(self, text, months):
        assert [r.months for r in find_date_ranges(text, TODAY)] == [months]

    @pytest.mark.parametrize("text", ["May 2024", "Processed 2021 records", "", "2020 users"])
    def test_not_ranges(self, text):
        assert find_date_ranges(text, TODAY) == []

    def test_month_formats_agree_with_each_other(self):
        years = {
            detect_experience(f"Experience\nEngineer\n{d}", "")["detected_years"]
            for d in ("Jan 2021 - Dec 2024", "01/2021 - 12/2024", "2021 - 2025")
        }
        assert years == {4}

    @pytest.mark.parametrize("jd,years", [
        ("In business for 15 years. Need 2+ years of experience.", 2),
        ("2-4 years experience", 2), ("5+ years building services", 5),
        ("At least 3 years of Python", 3), ("No figure given", 0),
    ])
    def test_requirement(self, jd, years):
        assert detect_experience("", jd)["required_years"] == years


class TestPhones:
    @pytest.mark.parametrize("phone", ["9876543210", "+919876543210", "919876543210", "+91 98765 43210"])
    def test_removed(self, phone):
        assert "76543" not in redact(f"Call {phone} today")[0].replace(" ", "")

    @pytest.mark.parametrize("text", ["2017-2021", "Acme 2017 2021", "Processed 4500000000 rows"])
    def test_kept(self, text):
        assert redact(text) == (text, {})


class TestCoach:
    RESUME = "Riya Sharma\n9876543210\nResponsible for PostgreSQL databases used by 12 teams."
    GOOD = "\u2022 Maintained PostgreSQL databases used by 12 teams\n\n**Key change:** Stronger verbs"

    def _reply(self, monkeypatch, *replies):
        prompts, queue = [], list(replies)

        async def fake(prompt, *, max_tokens):
            prompts.append(prompt)
            return queue.pop(0)

        monkeypatch.setattr(ai_coach, "_safe_text", fake)
        return prompts

    async def test_a_faithful_rewrite_is_returned(self, monkeypatch):
        prompts = self._reply(monkeypatch, self.GOOD)
        assert await ai_coach.rewrite_bullets(["responsible for"], self.RESUME, "") == self.GOOD
        assert len(prompts) == 1
        assert "Riya" not in prompts[0] and "9876543210" not in prompts[0]

    @pytest.mark.parametrize("bad", [
        "\u2022 Maintained PostgreSQL and Kubernetes for 12 teams\n**Key change:** Verbs",
        "\u2022 Maintained PostgreSQL for 12 teams\n**Key change:** Adds a 40% gain",
    ])
    async def test_inventions_are_still_refused(self, monkeypatch, bad):
        self._reply(monkeypatch, bad, bad, bad, bad)
        assert await ai_coach.rewrite_bullets(["x"], self.RESUME, "") == ai_coach.UNAVAILABLE
        content, source = await ai_coach.generate_with_fallback(
            "bullets", weak_phrases=["x"], resume_text=self.RESUME
        )
        assert source == "rules"
        # The resume's own fact is kept; the model's inventions are not.
        assert "12 teams" in content
        assert "Kubernetes" not in content and "40%" not in content

    def test_a_failure_falls_back_to_rule_based_content(self, monkeypatch):
        """After its attempts fail, the user gets the rule-based version, labelled."""
        import main

        async def unavailable(*_a, **_k):
            return ai_coach.UNAVAILABLE

        monkeypatch.setattr(ai_coach, "generate_one", unavailable)
        reply = TestClient(main.app).post(
            "/api/v1/ai-coach/generate",
            json={"mode": "roadmap", "missing_skills": ["kubernetes"]},
        )
        assert reply.status_code == 200
        body = reply.json()
        assert body["source"] == "rules"
        assert "Kubernetes" in body["content"]
        assert ai_coach.UNAVAILABLE not in body["content"]
