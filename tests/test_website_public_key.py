"""website_public_key is OPTIONAL on the wire (added to the API in api #186).

Two fixtures pin both states: the base golden has no ``website_public_key``
key and must parse to ``None``; the website golden has it and must parse to
its value.
"""

from __future__ import annotations

import json
from pathlib import Path

from xident.responses.session_result import SessionResult

TESTDATA = Path(__file__).parent / "testdata"


def _load(name: str) -> dict:
    return json.loads((TESTDATA / name).read_text(encoding="utf-8"))


def test_website_public_key_absent_on_the_base_golden() -> None:
    result = SessionResult.from_dict(_load("tenant_result_v1.golden.json"))
    assert result.website_public_key is None


def test_website_public_key_parsed_from_its_golden() -> None:
    result = SessionResult.from_dict(_load("tenant_result_v1_website.golden.json"))
    assert result.website_public_key == "pk_live_golden0001"
