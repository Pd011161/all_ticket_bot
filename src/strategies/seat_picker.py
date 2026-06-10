"""เลือกชื่อที่นั่งจากที่นั่งว่าง (available) ตาม priority_seat ก่อน แล้ว fallback ด้วย seat_strategy

ที่นั่งใน AllTicket ตั้งชื่อเป็น <แถว><คอลัมน์> เช่น "BF2" (แถว BF คอลัมน์ 2)
- priority_seat: qty=1 -> ["BF1","BF2",...] เลือกตัวแรกที่ว่าง
                 qty>1 -> [["BF1","BF2"],["BF3","BF4"],...] เลือกกลุ่มแรกที่ว่างครบทั้งกลุ่ม
- fallback: ใช้ seat_strategy เหนือที่นั่งว่างทั้งหมด (all_together / max_together / split_allowed)
"""
from __future__ import annotations

import re

from src.config import SeatStrategy


def pick(
    available: list[str],
    priority_seat: list[str | list[str]],
    qty: int,
    strategy: SeatStrategy,
) -> list[str]:
    """คืน list ชื่อที่นั่งที่เลือก (≤ qty); [] ถ้าเลือกไม่ได้เลย

    available = ชื่อที่นั่งว่าง เรียงตาม DOM order (แถวบน=ใกล้เวที, คอลัมน์น้อย->มาก)
    """
    avail_set = set(available)

    # 1) priority_seat ก่อน
    chosen = _pick_priority(avail_set, priority_seat, qty)
    if chosen:
        return chosen

    # 2) fallback: seat_strategy เหนือที่นั่งว่างทั้งหมด
    return _pick_by_strategy(available, qty, strategy)


def _pick_priority(avail: set[str], priority_seat: list[str | list[str]], qty: int) -> list[str]:
    for entry in priority_seat:
        if isinstance(entry, list):
            # กลุ่ม qty ตัว — เลือกถ้าว่างครบทั้งกลุ่ม
            if len(entry) >= qty and all(s in avail for s in entry[:qty]):
                return list(entry[:qty])
        else:
            # ตัวเดี่ยว (qty=1) — เลือกถ้าว่าง
            if qty == 1 and entry in avail:
                return [entry]
    return []


def _pick_by_strategy(available: list[str], qty: int, strategy: SeatStrategy) -> list[str]:
    if not available:
        return []
    if strategy == SeatStrategy.SPLIT_ALLOWED:
        return available[:qty]

    runs = _contiguous_runs(available)
    if strategy == SeatStrategy.ALL_TOGETHER:
        for run in runs:
            if len(run) >= qty:
                return run[:qty]
        return []

    # max_together: เติมจากบล็อกที่ใกล้เวทีก่อน (ติดกันเท่าที่ได้)
    chosen: list[str] = []
    for run in runs:
        for seat in run:
            if len(chosen) >= qty:
                return chosen
            chosen.append(seat)
    return chosen[:qty]


def seat_sort_key(seat: str) -> tuple[str, int]:
    """"BF2" -> ("BF", 2) ; "A10" -> ("A", 10)"""
    m = re.match(r"^([A-Za-z]+)(\d+)$", seat.strip())
    if m:
        return m.group(1), int(m.group(2))
    return seat.strip(), 0


def _contiguous_runs(seats: list[str]) -> list[list[str]]:
    """จัดกลุ่มที่นั่งที่อยู่แถวเดียวกันและคอลัมน์ต่อเนื่องกัน (input ตาม DOM order)"""
    runs: list[list[str]] = []
    current: list[str] = []
    prev_row: str | None = None
    prev_col: int | None = None

    for seat in seats:
        row, col = seat_sort_key(seat)
        if row == prev_row and prev_col is not None and col == prev_col + 1:
            current.append(seat)
        else:
            if current:
                runs.append(current)
            current = [seat]
        prev_row, prev_col = row, col

    if current:
        runs.append(current)
    return runs
