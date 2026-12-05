"""The min_age texts match the API: 19 is checked at 19.

Since api 53764a0b (2026-11-16) the API stores ``min_age`` exactly (19 stays
19) and reports that stored age as ``checks.age.gate``. It no longer rounds the
age up to one of 12, 15, 18, 21 or 25, and a website in Auto Mode may leave
``min_age`` out. These checks keep the old rounding text out of what a
developer reads: the README, the library source and the examples.

A leading comment marker ("#", "#:", " * ", "//") is removed from each line
and whitespace is then collapsed, so a phrase wrapped over two lines, comment
lines included, is still found. CHANGELOG-style history is not read, and
neither is this file.
(projects plans/sdk-min-age-texts.md)
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

FILES = sorted(
    [
        ROOT / "README.md",
        *(ROOT / "src" / "xident").rglob("*.py"),
        *(ROOT / "examples").glob("*.py"),
    ]
)

STALE = [
    re.compile(r"enforced as", re.I),
    re.compile(
        r"\bround(s|ed|ing)?\b(\s+\S+){0,2}\s+(up|to (the )?(next )?band|to 1[2-9]|to 2[0-5])\b",
        re.I,
    ),
    re.compile(r"enforces that band", re.I),
    re.compile(r"turns 19 into 21", re.I),
    re.compile(r"enforce[sd]? (the )?band", re.I),
    re.compile(r"\bband 21\b", re.I),
    re.compile(r"checked as 21", re.I),
    re.compile(r"age band", re.I),
    re.compile(r"the band 12", re.I),
    re.compile(r"session'?s band", re.I),
    re.compile(r"\brounds? it\b", re.I),
    re.compile(r"\bthe band (the session|it was)\b", re.I),
]


_COMMENT_MARKER = re.compile(r"^\s*(\*|#:?|//)\s?", re.M)


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", _COMMENT_MARKER.sub("", text))


def stale_hits(text: str) -> list[str]:
    flat_text = flat(text)
    return [p.pattern for p in STALE if p.search(flat_text)]


def test_the_file_list_is_not_empty() -> None:
    # Fails if a path change makes the guard read nothing.
    assert ROOT / "README.md" in FILES
    assert any(f.name == "verification.py" for f in FILES)
    assert any(f.parent.name == "examples" for f in FILES)


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_rounding_text(path: Path) -> None:
    assert stale_hits(path.read_text(encoding="utf-8")) == []


KNOWN_STALE_PHRASES = [
    "Xident rounds it up to the next of 12, 15, 18, 21 or 25",
    "so 19 is Enforced As 21",
    "min_age is rounded\n  up to the next band",
    "it rounds to the band",
    "The API enforces a band (19 is enforced as 21)",
    "19 and 20 are enforced as band 21",
    "19 is checked as 21",
    "Verified! Age band: 21+",
    "the age gate (the band 12, 15, 18, 21 or 25)",
    "the gate is the session's band",
    "The SDK sends min_age as given; the API rounds it.",
    # Wrapped across comment lines: the "#" or " * " must not split it.
    "so 19 is enforced\n    # as 21",
    "the API rounds\n     * it",
    "the gate, the band the session was checked against",
    "the API enforces that band for the session",
    "the API turns 19 into 21",
    "the API enforces the band",
]


@pytest.mark.parametrize("phrase", KNOWN_STALE_PHRASES)
def test_the_guard_catches_known_stale_phrases(phrase: str) -> None:
    # Fails if a pattern is loosened so far that it misses a known stale phrase.
    assert stale_hits(phrase) != []


@pytest.mark.parametrize("pattern", STALE, ids=lambda p: p.pattern)
def test_every_stale_pattern_catches_a_known_phrase(pattern: re.Pattern[str]) -> None:
    # Fails if a pattern is removed or broken while another pattern still
    # catches the same phrases, so each pattern keeps a phrase of its own.
    assert any(pattern.search(flat(p)) for p in KNOWN_STALE_PHRASES), pattern.pattern


@pytest.mark.parametrize(
    "phrase",
    [
        "the camera check starts from the next of 12, 15, 18, 21 or 25 at or above it",
        "liveness and/or age bracket, no document",
        "without a network round trip",
        "risk band",
        "So 19 is checked at 19 on a document and from 21 on the camera.",
    ],
)
def test_the_guard_leaves_correct_phrases_alone(phrase: str) -> None:
    assert stale_hits(phrase) == []


def test_the_readme_min_age_paragraph_says_auto_mode_and_the_exact_age() -> None:
    paragraphs = [flat(p) for p in re.split(r"\n\s*\n", (ROOT / "README.md").read_text("utf-8"))]
    matches = [p for p in paragraphs if "**`min_age`**" in p]
    assert len(matches) == 1
    paragraph = matches[0]
    assert "unless the website uses Auto Mode (a content category)" in paragraph
    assert "19 is checked at 19 on a document and from 21 on the camera" in paragraph
    assert "the content category's default where there is none" in paragraph
