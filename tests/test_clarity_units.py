"""The clarity pass counts each bullet, not the whole section, as one unit."""

from services.signal_noise_analyzer import _split_sentences, analyze_signal_to_noise

RESUME = """Jane Doe
EXPERIENCE
Engineer, Acme  2021 - 2023
- Built internal tools that cut report time by 40%
- Designed REST APIs serving 2M requests per day
• Responsible for the caching layer, reducing latency
  by 35% across all regions
EDUCATION
B.Tech, 2017 - 2021
"""


def test_bullets_without_full_stops_are_separate_units():
    result = analyze_signal_to_noise(RESUME)
    assert result["quantified_sentences"] == 3
    assert result["total_sentences_analyzed"] == 4


def test_a_wrapped_bullet_stays_one_unit():
    units = _split_sentences("- Responsible for the caching layer, reducing latency\nby 35% across all regions")
    assert units == ["Responsible for the caching layer, reducing latency by 35% across all regions"]


def test_sentences_inside_one_line_still_split():
    units = _split_sentences("Led the migration to AWS. Cut hosting costs by 30% in a year.")
    assert len(units) == 2
