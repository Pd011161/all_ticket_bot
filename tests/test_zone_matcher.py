from __future__ import annotations

from src.config import ZoneMatchingMode
from src.utils.zone_matcher import matches_zone


def test_exact_match_case_insensitive():
    assert matches_zone("C3", "c3", ZoneMatchingMode.EXACT) is True
    assert matches_zone("C3", "C30", ZoneMatchingMode.EXACT) is False


def test_pattern_match():
    assert matches_zone("A1", "A*", ZoneMatchingMode.PATTERN) is True
    assert matches_zone("A12", "A*", ZoneMatchingMode.PATTERN) is True
    assert matches_zone("B1", "A*", ZoneMatchingMode.PATTERN) is False
