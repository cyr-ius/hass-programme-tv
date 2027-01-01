"""Tests for the programme guide model."""

from typing import Any

import pytest

from custom_components.programme_tv.epg import parse_programs

VALID = {"title": "News", "date": 1767294000, "duration": 1800}


@pytest.mark.parametrize(
    "invalid",
    [{"title": "No date"}, VALID | {"date": 10**20}, VALID | {"duration": 10**20}],
)
def test_unusable_program_is_skipped(invalid: dict[str, Any]) -> None:
    """Test an unusable program does not hide the others."""
    assert [program.title for program in parse_programs([invalid, VALID])] == ["News"]
