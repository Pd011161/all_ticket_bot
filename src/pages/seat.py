from __future__ import annotations

import logging
import time

from playwright.async_api import Page

from src.config import BookingConfig, SeatStrategy
from src.strategies import seat_picker
from src.strategies.seat_picker import seat_sort_key
from src.utils.locators import click_first, first_present

logger = logging.getLogger(__name__)

# อ่านผังที่นั่งครั้งเดียว -> คืน [{row, col, available}] เรียงตาม DOM (แถวใกล้เวที->ไกล, คอลัมน์น้อย->มาก)
# seatName = ข้อความ td.header-row (เช่น "BF") + ลำดับคอลัมน์ (1-based) ของ td ที่ไม่ใช่ header
_READ_GRID_JS = """() => {
  const out = [];
  const rows = [...document.querySelectorAll('tr')].filter(tr => tr.querySelector('td.header-row'));
  for (const tr of rows) {
    const head = tr.querySelector('td.header-row');
    const label = (head.textContent || '').trim();
    if (!label) continue;
    const cells = [...tr.children].filter(td => td.tagName === 'TD' && !td.classList.contains('header-row'));
    cells.forEach((td, i) => {
      const svg = td.querySelector('svg.seat');
      if (!svg) return;
      out.push({ row: label, col: i + 1, available: svg.classList.contains('available') });
    });
  }
  return out;
}"""


class SeatPage:
    """เลือกที่นั่ง + ยอมรับเงื่อนไข + กด Booking (step9–11)"""

    CONSENT_CHECKBOX = ["#GMM10", ".event_consent input[type='checkbox']", "input[type='checkbox']"]
    CONSENT_LABEL = ["label[for='GMM10']", ".event_consent label"]
    BOOK_BUTTON = ["button.btn-book", "button:has-text('Booking')"]

    def __init__(self, page: Page, config: BookingConfig):
        self.page = page
        self.config = config

    async def has_seats(self) -> bool:
        return await self.page.locator("svg.seat").count() > 0

    async def book_seats_here(self, strategy: SeatStrategy | None = None) -> bool:
        """step9: เลือกที่นั่ง -> step10: ติ๊ก consent -> step11: กด Booking. คืน True ถ้าสำเร็จ"""
        t0 = time.monotonic()
        if not await self._select_seats(strategy):
            return False
        t1 = time.monotonic()
        await self._accept_consent()
        t2 = time.monotonic()
        if not await click_first(self.page, self.BOOK_BUTTON):
            logger.warning("Step 11: ไม่เจอปุ่ม Booking")
            return False
        logger.info(
            f"Step 11: clicked Booking | timing: seats={(t1 - t0) * 1000:.0f}ms "
            f"consent={(t2 - t1) * 1000:.0f}ms book={(time.monotonic() - t2) * 1000:.0f}ms"
        )
        return True

    async def _select_seats(self, strategy: SeatStrategy | None) -> bool:
        tg = time.monotonic()
        grid = await self.page.evaluate(_READ_GRID_JS)
        available = [f"{s['row']}{s['col']}" for s in grid if s["available"]]
        logger.info(
            f"Step 9: read grid {len(grid)} seats ({len(available)} ว่าง) ใน {(time.monotonic() - tg) * 1000:.0f}ms"
        )
        if not available:
            logger.info("Step 9: ไม่มีที่นั่งว่างในโซนนี้")
            return False

        strat = strategy or self._default_strategy()
        chosen = seat_picker.pick(available, self.config.priority_seat, self.config.target_ticket_quantity, strat)
        if not chosen:
            logger.info(f"Step 9: เลือกที่นั่งไม่ได้ (ว่าง {len(available)} ที่, strategy={strat.value})")
            return False

        clicked: list[str] = []
        for seat in chosen:
            if await self._click_seat(seat):
                clicked.append(seat)
        if not clicked:
            return False

        qty = self.config.target_ticket_quantity
        if len(clicked) < qty and not self.config.fallback.allow_partial_quantity:
            logger.info(f"Step 9: ได้ {len(clicked)}/{qty} ที่ แต่ strict quantity -> ข้าม")
            return False
        logger.info(f"Step 9: selected {len(clicked)} seat(s): {clicked}")
        return True

    async def _click_seat(self, seat: str) -> bool:
        """คลิก svg.seat ของที่นั่งชื่อ seat (เช่น "BF2") ผ่าน JS — คืน True ถ้าคลิกได้และยังว่าง"""
        row, col = seat_sort_key(seat)
        ok = await self.page.evaluate(
            """([row, col]) => {
                const rows = [...document.querySelectorAll('tr')].filter(tr => {
                    const h = tr.querySelector('td.header-row');
                    return h && (h.textContent || '').trim() === row;
                });
                for (const tr of rows) {
                    const cells = [...tr.children].filter(td => td.tagName === 'TD' && !td.classList.contains('header-row'));
                    const td = cells[col - 1];
                    if (!td) continue;
                    const svg = td.querySelector('svg.seat.available');
                    if (!svg) return false;  // ไม่ว่างแล้ว (โดนตัดหน้า)
                    svg.dispatchEvent(new MouseEvent('click', { bubbles: true }));
                    return true;
                }
                return false;
            }""",
            [row, col],
        )
        return bool(ok)

    async def _accept_consent(self) -> None:
        """step10: ติ๊ก consent checkbox (คลิก label ถ้า input ถูกซ่อน/สไตล์)"""
        checkbox = await first_present(self.page, self.CONSENT_CHECKBOX)
        if checkbox is None:
            return
        logger.info("Step 10: accept consent checkbox")
        await click_first(self.page, self.CONSENT_LABEL, timeout=2000)
        try:
            if not await checkbox.is_checked():
                await checkbox.check(force=True)
        except Exception:
            pass

    def _default_strategy(self) -> SeatStrategy:
        steps = self.config.seat_strategy
        return steps[0].strategy if steps else SeatStrategy.ALL_TOGETHER
