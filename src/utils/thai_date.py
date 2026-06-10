from __future__ import annotations

import re
from datetime import date

# เดือนภาษาไทย (index 1-12)
_THAI_MONTHS = [
    "",
    "มกราคม",
    "กุมภาพันธ์",
    "มีนาคม",
    "เมษายน",
    "พฤษภาคม",
    "มิถุนายน",
    "กรกฎาคม",
    "สิงหาคม",
    "กันยายน",
    "ตุลาคม",
    "พฤศจิกายน",
    "ธันวาคม",
]


def iso_to_thai_parts(iso_date: str) -> tuple[int, str, int]:
    """แปลง ISO date (YYYY-MM-DD) เป็น (วัน, ชื่อเดือนไทย, ปี พ.ศ.)

    เช่น "2026-08-22" -> (22, "สิงหาคม", 2569)
    """
    d = date.fromisoformat(_pad_iso(iso_date))
    return d.day, _THAI_MONTHS[d.month], d.year + 543


def row_matches_session(row_text: str, iso_date: str) -> bool:
    """เช็คว่าข้อความในแถว/บล็อก perform ตรงกับวันที่ที่ต้องการไหม

    row_text ตัวอย่าง: "HAT YAI : วันแสดง 22 สิงหาคม 2569 ..."
    ต้องเจอครบทั้ง วัน / เดือนไทย / ปี พ.ศ. เพื่อกันชนเลขวันซ้ำข้ามเดือน
    """
    day, month_th, year_be = iso_to_thai_parts(iso_date)
    return month_th in row_text and str(year_be) in row_text and _has_day_token(row_text, day)


def _pad_iso(v: str) -> str:
    """normalize date ให้เป็น YYYY-MM-DD เติม 0 เอง กัน date.fromisoformat พัง (2026-8-5 -> 2026-08-05)"""
    parts = v.strip().split("-")
    if len(parts) == 3 and all(p.strip().isdigit() for p in parts):
        y, m, d = parts
        return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
    return v.strip()


def _has_day_token(text: str, day: int) -> bool:
    """หาเลขวันแบบเป็นคำ (กัน 5 ไปแมตช์กับ 25/15)"""
    return re.search(rf"(?<!\d){day}(?!\d)", text) is not None
