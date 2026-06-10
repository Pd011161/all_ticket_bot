from __future__ import annotations

from src.config import SeatStrategy
from src.strategies import seat_picker


def test_priority_group_picked_when_all_available():
    available = ["BF1", "BF2", "BF3", "AF1", "AF2"]
    priority = [["BF3", "BF4"], ["AF1", "AF2"]]  # BF4 ไม่ว่าง -> ข้ามไปกลุ่มที่ว่างครบ
    chosen = seat_picker.pick(available, priority, qty=2, strategy=SeatStrategy.ALL_TOGETHER)
    assert chosen == ["AF1", "AF2"]


def test_priority_single_seat_qty1():
    available = ["BF2", "BF3"]
    priority = ["BF1", "BF2", "BF3"]  # BF1 ไม่ว่าง -> เอา BF2
    chosen = seat_picker.pick(available, priority, qty=1, strategy=SeatStrategy.SPLIT_ALLOWED)
    assert chosen == ["BF2"]


def test_fallback_all_together_finds_contiguous_block():
    available = ["A1", "A3", "A4", "A5"]  # A1 เดี่ยว, A3-A5 ติดกัน
    chosen = seat_picker.pick(available, priority_seat=[], qty=2, strategy=SeatStrategy.ALL_TOGETHER)
    assert chosen == ["A3", "A4"]


def test_fallback_all_together_none_when_no_block():
    available = ["A1", "A3", "A5"]  # ไม่มีบล็อกติดกัน 2 ที่
    chosen = seat_picker.pick(available, priority_seat=[], qty=2, strategy=SeatStrategy.ALL_TOGETHER)
    assert chosen == []


def test_fallback_split_allowed_takes_first_n():
    available = ["A1", "A3", "A5"]
    chosen = seat_picker.pick(available, priority_seat=[], qty=2, strategy=SeatStrategy.SPLIT_ALLOWED)
    assert chosen == ["A1", "A3"]


def test_fallback_max_together_fills_from_runs():
    available = ["A1", "A2", "B5"]
    chosen = seat_picker.pick(available, priority_seat=[], qty=3, strategy=SeatStrategy.MAX_TOGETHER)
    assert chosen == ["A1", "A2", "B5"]


def test_priority_falls_through_to_strategy_when_no_group_available():
    available = ["C1", "C2"]
    priority = [["BF1", "BF2"]]  # ไม่ว่างเลย -> fallback strategy
    chosen = seat_picker.pick(available, priority, qty=2, strategy=SeatStrategy.ALL_TOGETHER)
    assert chosen == ["C1", "C2"]
