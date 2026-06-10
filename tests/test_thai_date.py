from __future__ import annotations

from src.utils.thai_date import iso_to_thai_parts, row_matches_session


def test_iso_to_thai_parts():
    assert iso_to_thai_parts("2026-08-22") == (22, "สิงหาคม", 2569)
    assert iso_to_thai_parts("2026-9-5") == (5, "กันยายน", 2569)  # เติม 0 เอง


def test_row_matches_session_true():
    row = "HAT YAI : วันแสดง 22 สิงหาคม 2569 - ราคาบัตร..."
    assert row_matches_session(row, "2026-08-22") is True


def test_row_matches_session_wrong_month():
    row = "PHITSANULOK : วันแสดง 5 กันยายน 2569"
    assert row_matches_session(row, "2026-08-05") is False  # เดือนไม่ตรง


def test_row_matches_session_day_token_not_substring():
    # วันที่ 5 ต้องไม่ match กับ "25" หรือ "15"
    row = "วันแสดง 25 กันยายน 2569"
    assert row_matches_session(row, "2026-09-05") is False
    assert row_matches_session(row, "2026-09-25") is True
