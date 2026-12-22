"""Employment date ranges, read the ways people actually write them.

The experience detector and the recency weighting each had their own pattern,
and both needed the two years side by side. "Jan 2021 - Mar 2025" and
"01/2021 - 03/2025" have a month in between, so finished jobs written either
way counted as zero years, and the candidate was marked down as underqualified.
"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*|(?:0?[1-9]|1[0-2])\s*[/.]\s*"
_RANGE_RE = re.compile(
    rf"(?<![\d/])(?P<m1>{_MONTH})?(?P<y1>20\d{{2}})"
    r"\s*(?:[-\u2010-\u2015]+|\bto\b|\buntil\b)\s*"
    rf"(?:(?P<m2>{_MONTH})?(?P<y2>20\d{{2}})(?!\d)|(?P<open>present|current|now|till date|ongoing)\b)",
    re.I,
)
# "May - Aug 2024": the year is written once, at the end.
_ONE_YEAR_RE = re.compile(
    rf"\b(?P<m1>{_MONTH})\s*[-\u2010-\u2015]+\s*(?P<m2>{_MONTH})(?P<y2>20\d{{2}})(?!\d)", re.I
)


@dataclass(frozen=True)
class DateRange:
    start: int      # offsets of the range in the text
    end: int
    end_year: int
    months: int


def _month(text: str | None) -> int | None:
    if not text:
        return None
    digits = re.match(r"\d+", text.strip())
    if digits:
        return int(digits.group(0))
    return _MONTHS.index(text.strip()[:3].lower()) + 1


def find_date_ranges(text: str, today: datetime.date | None = None) -> list[DateRange]:
    """Every range in the text, in order.

    Months are used only when both ends have one. Otherwise the length is the
    difference in years, which is what "2021 - 2024" has always meant here.
    """
    today = today or datetime.date.today()
    found = []
    for match in _RANGE_RE.finditer(text or ""):
        is_open = bool(match["open"])
        end_year = today.year if is_open else int(match["y2"])
        first = _month(match["m1"])
        last = today.month if is_open else _month(match["m2"])
        months = (end_year - int(match["y1"])) * 12
        if first and last:
            months += last - first + 1
        found.append(DateRange(*match.span(), end_year, max(0, months)))
    for match in _ONE_YEAR_RE.finditer(text or ""):
        if any(r.start < match.end() and match.start() < r.end for r in found):
            continue
        months = _month(match["m2"]) - _month(match["m1"]) + 1
        found.append(DateRange(*match.span(), int(match["y2"]), max(0, months)))
    return sorted(found, key=lambda r: r.start)
