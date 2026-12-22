import re

SECTION_KEYWORDS = {
    "summary":    ["summary", "objective", "profile", "about", "overview"],
    "experience": ["experience", "work history", "employment", "internship", "work experience"],
    "education":  ["education", "academic", "qualification", "degree", "university", "college"],
    "skills":     ["skills", "technical skills", "core competencies", "technologies", "tools"],
    "projects":   ["projects", "personal projects", "academic projects", "portfolio"],
    "certifications": ["certification", "certificate", "courses", "training", "achievements"],
}


# A heading is a line that is *only* a heading. This used to be "any line under
# 50 characters containing one of the keywords above", so the bullet "Built
# developer tools with Python" opened a Skills section: the bullet itself was
# dropped, and every bullet after it was scored as a bare skills list.
_HEADINGS = {
    "summary": r"summary|objective|profile|about(?: me)?|overview",
    "experience": r"experiences?|work history|employment(?: history)?|internships?",
    "education": r"education|academics?|qualifications?|academic background",
    "skills": r"skills?|(?:core )?competencies|technologies|tools|tech stack",
    "projects": r"projects?|portfolio",
    "certifications": r"certifications?|certificates?|courses|coursework|trainings?|achievements?",
}
_MODIFIERS = (
    r"professional|personal|academic|educational|technical|technology|core|key|relevant|career|"
    r"work|working|industry|industrial|practical|research|selected|notable|major|other|"
    r"additional|executive|side|open source|project|internship|and|or|of|my|the"
)
_HEADING_RES = {
    section: re.compile(rf"\b(?:{pattern})\b") for section, pattern in _HEADINGS.items()
}
_FILLER_RE = re.compile(rf"\b(?:{'|'.join(_HEADINGS.values())}|{_MODIFIERS})\b")
# Where a heading names two sections, the earlier one here wins: "Work
# Experience and Projects" is Experience, "Education and Training" is Education.
_PRECEDENCE = ("skills", "experience", "projects", "education", "certifications", "summary")
_BULLET_RE = re.compile(r"^[-*\u2022\u25aa\u25cf\u2023>\u00b7]|^\(cid:\d+\)")
# "Skills: Python, SQL" is a heading and its content on one line. Limited to
# these, because "Tools: Docker" is usually a detail line inside a project.
_INLINE_RE = re.compile(r"^((?:technical |key |core )?skills|summary|education)\s*:\s*(\S.*)$", re.I)


def heading_section(line: str) -> str | None:
    """The section this line opens, or None when the line is ordinary text."""
    text = line.strip()
    if not text or len(text) >= 50 or _BULLET_RE.match(text):
        return None
    words = re.sub(r"[^a-z]+", " ", text.lower()).strip()
    if not words or re.search(r"\d", text) or text.endswith("."):
        return None
    if _FILLER_RE.sub(" ", words).strip():
        return None  # something other than heading words is on the line
    if words.startswith("project"):
        return "projects"  # "Project Experience" describes projects, not jobs
    for section in _PRECEDENCE:
        if _HEADING_RES[section].search(words):
            return section
    return None


def parse_sections(text: str) -> dict:
    sections = {k: [] for k in SECTION_KEYWORDS}
    sections["other"] = []
    current_section = "other"

    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue

        section = heading_section(stripped)
        if section:
            current_section = section
            continue

        # Same 50-character limit headings have always had. A longer list is still
        # read as part of the section above it, which the committed evaluation
        # baseline depends on.
        inline = _INLINE_RE.match(stripped) if len(stripped) < 50 else None
        if inline:
            current_section = heading_section(inline.group(1)) or current_section
            sections[current_section].append(inline.group(2).strip())
            continue

        # Two-column PDFs can put a heading beside unrelated text, separated by
        # a wide gap: "Vite                EXPERIENCE".
        cells = re.split(r"\s{3,}", stripped)
        opened = [s for s in map(heading_section, cells) if s] if len(cells) > 1 else []
        if opened:
            rest = [c for c in cells if not heading_section(c)]
            if rest:
                sections[current_section].append("  ".join(rest))
            current_section = opened[-1]
            continue

        sections[current_section].append(stripped)

    return {k: "\n".join(v) for k, v in sections.items()}


def score_sections(sections: dict) -> dict:
    scores = {}
    for section, content in sections.items():
        if section == "other":
            continue
        words = len(content.split())
        has_numbers = bool(re.search(r'\d+', content))
        has_bullets = bool(re.search(r'[-•*]', content))

        if words == 0:
            scores[section] = 0
        elif words < 20:
            scores[section] = 30
        elif words < 50:
            scores[section] = 50 + (20 if has_numbers else 0)
        else:
            base = 65
            if has_numbers:
                base += 15
            if has_bullets:
                base += 10
            scores[section] = min(100, base)

    return scores