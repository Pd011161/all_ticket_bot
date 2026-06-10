from __future__ import annotations

import logging

from playwright.async_api import Locator, Page

from src.config import BookingConfig
from src.utils.thai_date import row_matches_session

logger = logging.getLogger(__name__)


class ConcertPage:
    """หน้าคอนเสิร์ต AllTicket (step1, step4)

    มี 2 แบบของปุ่มซื้อ:
      1) รอบเดียว: ปุ่ม "COMING SOON" (button.btn-light-atk) -> เปลี่ยนเป็น "BUY NOW" (button.btn-atk-primary)
      2) หลายรอบ/หลายที่: ตาราง perform แต่ละบล็อกมี location+วันที่ + รูปปุ่ม BUY (img.rfPerform)
         -> เลือกบล็อกที่ตรง concert_location + concert_date แล้วคลิก img.rfPerform
    """

    # หาเฉพาะปุ่มที่ "มองเห็นได้" จริง (:visible) กันไปเจอปุ่มซ่อนใน template/modal เป็นตัวแรก
    BUY_NOW = [
        "button.btn-atk-primary:visible",
        "button.btn.btn-atk-primary:visible",
        "button:visible:has-text('BUY NOW')",
    ]
    COMING_SOON = "button.btn-light-atk"
    PERFORM_IMG = "img.rfPerform"

    def __init__(self, page: Page, config: BookingConfig):
        self.page = page
        self.config = config

    async def open(self) -> None:
        logger.info(f"Step 1: open concert {self.config.concert_link}")
        await self.page.goto(self.config.concert_link, wait_until="domcontentloaded")

    async def find_buy_target(self, dates: list[str]) -> Locator | None:
        """หา target ที่กดได้ตอนนี้: perform image (ตาม location+date) ก่อน, ไม่งั้น BUY NOW

        คืน Locator ที่พร้อมคลิก หรือ None ถ้ายังไม่เปิดขาย
        """
        # แบบหลายรอบ: ตาราง perform (ถ้ามีบล็อกที่ตรง location+date)
        if await self.page.locator(self.PERFORM_IMG).count() > 0:
            badge = await self._find_perform_badge(dates)
            if badge is not None:
                return badge
            # มี perform แต่ยังไม่ตรง -> ลองดูปุ่ม BUY NOW ต่อ (เผื่อหน้าเดียวกันมีปุ่มซื้อ)

        # แบบรอบเดียว: BUY NOW (กดได้) — หาตัวที่ visible ตัวแรก (COMING SOON = ยังไม่เปิด)
        for sel in self.BUY_NOW:
            loc = self.page.locator(sel).first
            if await loc.count() > 0:
                logger.info(f"Found BUY NOW button ({sel})")
                return loc
        return None

    async def _find_perform_badge(self, dates: list[str]) -> Locator | None:
        """หา img.rfPerform ในบล็อก row-layout ที่ text ตรง concert_location + วันที่ใน dates (ตาม priority)"""
        blocks = self.page.locator(".row-layout").filter(has=self.page.locator(self.PERFORM_IMG))
        n = await blocks.count()
        loc = self.config.concert_location

        for iso_date in dates:  # priority: วันแรกก่อน
            for i in range(n):
                block = blocks.nth(i)
                text = (await block.inner_text()).replace("\n", " ")
                if loc and loc.lower() not in text.lower():
                    continue
                if not row_matches_session(text, iso_date):
                    continue
                img = block.locator(self.PERFORM_IMG).first
                if await img.count() > 0:
                    logger.info(f"Found perform: location={loc} date={iso_date}")
                    return img
        return None

    async def has_coming_soon(self) -> bool:
        """ยังขึ้น COMING SOON อยู่ไหม (รอบเดียว, ยังไม่เปิดขาย)"""
        btn = self.page.locator(self.COMING_SOON).first
        return await btn.count() > 0 and await btn.is_visible()

    async def click_target(self, target: Locator) -> None:
        """คลิกปุ่มซื้อ/รูป perform — Playwright click จริงก่อน (trusted event + รอ actionable), ไม่ได้ค่อย JS click"""
        logger.info("Clicking buy target")
        try:
            await target.click(timeout=5000)
        except Exception as e:
            logger.info(f"Playwright click ไม่สำเร็จ ({e}) — fallback JS click")
            await target.evaluate("el => el.click()")
