import datetime
import re

from services.date_ranges import find_date_ranges
from services.section_parser import parse_sections

# A year range is only work experience if it sits under a work heading. Read
# separately from the "8 years of experience" claim, so the two can be scoped
# differently — they are written in different places on a resume.
_EXPLICIT_YEARS = re.compile(r"(\d+)\+?\s*years?\s*(?:of\s*)?(?:experience)?")


# "2-4 years" asks for at least two, so the lower number is the requirement.
_REQUIRED_YEARS = re.compile(r"(\d+)\s*(?:\+|(?:[-–—]|to)\s*\d+\s*\+?)?\s*years?")
# Sentences where the years describe the employer rather than the candidate.
_ABOUT_EMPLOYER = re.compile(
    r"\b(?:in business|founded|established|anniversary|combined|"
    r"(?:our|the) (?:company|team|firm|founders)|we have been|we've been|years old)\b"
)


def _sum_year_ranges(text: str, today: datetime.date | None = None) -> int:
    """Total years across every range, rounded to the nearest whole year."""
    months = sum(r.months for r in find_date_ranges(text, today))
    return (months + 6) // 12


def _required_years(job_description: str) -> int:
    """The largest number of years the posting asks the *candidate* for."""
    years = []
    for sentence in re.split(r"(?<=[.!?;])\s+|\n", job_description.lower()):
        if not _ABOUT_EMPLOYER.search(sentence):
            years += [int(n) for n in _REQUIRED_YEARS.findall(sentence) if int(n) < 20]
    return max(years, default=0)


def _experience_scope(resume_text: str) -> tuple[str, bool]:
    """The text whose year ranges count as work experience.

    Measured problem: the ranges were matched across the whole document and
    summed, so a degree dated 2019-2023 added four years of "experience" on top
    of the actual jobs. That inflated seniority, which assess_level() then turns
    into a multiplier on the final score — a candidate three years into their
    career was being scored as senior.

    Returns the Experience section alone when there is one. When there is not —
    an unsectioned resume, or headings this parser does not recognise — falls
    back to the whole document, because a wrong-but-populated number beats
    reporting nought years for every such resume. The caller flags that case.
    """
    experience = (parse_sections(resume_text).get("experience") or "").strip()
    if experience:
        return experience, False
    return resume_text, True


def detect_experience(resume_text: str, job_description: str) -> dict:
    scope_text, low_confidence = _experience_scope(resume_text)
    total_years = _sum_year_ranges(scope_text)

    # Explicit claims stay whole-document on purpose. "Senior engineer with 8
    # years of experience" is written in a summary or headline, above any
    # section heading, so scoping it to the Experience block would drop it.
    explicit_years = [
        int(n) for n in _EXPLICIT_YEARS.findall(resume_text.lower()) if int(n) < 30
    ]

    detected_years = max(total_years, max(explicit_years) if explicit_years else 0)

    # Detect required years from JD
    required_years = _required_years(job_description)

    if detected_years < 2:
        level = "junior"
    elif detected_years < 5:
        level = "mid"
    else:
        level = "senior"

    meets_requirement = detected_years >= required_years if required_years > 0 else True

    return {
        "detected_years": detected_years,
        "required_years": required_years,
        "level": level,
        "meets_requirement": meets_requirement,
        "gap_years": max(0, required_years - detected_years),
        # True when the years came from the whole document rather than a real
        # Experience section, so consumers can discount them.
        "low_confidence": low_confidence,
    }
