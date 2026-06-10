from __future__ import annotations

import fnmatch

from src.config import ZoneMatchingMode


def matches_zone(zone_name: str, pattern: str, mode: ZoneMatchingMode) -> bool:
    if mode == ZoneMatchingMode.EXACT:
        return zone_name.strip().lower() == pattern.strip().lower()
    return fnmatch.fnmatch(zone_name.strip().lower(), pattern.strip().lower())
