"""Best-effort "reporting period" label for a report, e.g. "Q3 2023".

There's no portal-side field for this — it has to be read off the filename
or the document's own text. Regex over a handful of common GP-report naming
conventions, tried filename-first (cheap, usually reliable) then against the
first page of extracted text. Returns None rather than guessing when nothing
matches, so an un-inferable period surfaces honestly as "period unknown" at
the citation layer instead of a fabricated date.
"""

from __future__ import annotations

import re

_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|"
    "november|december"
)
_QUARTER_WORDS = {"first": 1, "second": 2, "third": 3, "fourth": 4}

_LETTER_BOUNDARY = r"(?<![A-Za-z])"
_YEAR = r"(?<!\d)((?:20)\d{2})(?!\d)"

_PATTERNS = [
    # Q3_2023, Q3-2023, Q3 2023 (regex \b treats "_" as a word char, so
    # filenames using underscores as separators need explicit lookarounds
    # instead — \b silently fails to match "Q3_2023").
    re.compile(rf"{_LETTER_BOUNDARY}Q([1-4])[\s_-]*{_YEAR}", re.IGNORECASE),
    re.compile(rf"{_YEAR}[\s_-]*Q([1-4])(?![A-Za-z0-9])", re.IGNORECASE),
    re.compile(
        rf"{_LETTER_BOUNDARY}(first|second|third|fourth)[\s_-]+quarter[,\s_-]*{_YEAR}",
        re.IGNORECASE,
    ),
    re.compile(rf"{_LETTER_BOUNDARY}({_MONTHS})[\s_-]+{_YEAR}", re.IGNORECASE),
    re.compile(_YEAR),
]


def _normalize(match: re.Match, pattern_index: int) -> str:
    groups = match.groups()
    if pattern_index == 0:  # Q3 2023
        return f"Q{groups[0]} {groups[1]}"
    if pattern_index == 1:  # 2023 Q3
        return f"Q{groups[1]} {groups[0]}"
    if pattern_index == 2:  # Third Quarter 2023
        return f"Q{_QUARTER_WORDS[groups[0].lower()]} {groups[1]}"
    if pattern_index == 3:  # September 2023
        return f"{groups[0].capitalize()} {groups[1]}"
    return groups[0]  # bare year, weakest signal


def _search(text: str) -> str | None:
    for index, pattern in enumerate(_PATTERNS):
        match = pattern.search(text)
        if match:
            return _normalize(match, index)
    return None


def guess_reporting_period(filename: str, first_page_text: str) -> str | None:
    return _search(filename) or _search(first_page_text)
