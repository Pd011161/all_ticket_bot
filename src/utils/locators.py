"""ตัวช่วยหา element แบบ primary + fallback

ลองหลาย selector ตามลำดับ (ตัวแรก = แม่นสุด, ตัวถัดไป = สำรองเผื่อ id/โครงสร้างเปลี่ยน)
"""
from __future__ import annotations

import logging

from playwright.async_api import Locator, Page

logger = logging.getLogger(__name__)


async def first_present(page: Page, selectors: list[str]) -> Locator | None:
    """คืน locator ตัวแรกที่มีใน DOM (count > 0) จากลำดับ selector"""
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0:
                return loc
        except Exception:
            continue
    return None


async def first_visible(page: Page, selectors: list[str]) -> Locator | None:
    """คืน locator ตัวแรกที่ 'มองเห็นได้' จากลำดับ selector"""
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0 and await loc.is_visible():
                return loc
        except Exception:
            continue
    return None


async def click_first(page: Page, selectors: list[str], *, timeout: float = 5000) -> bool:
    """คลิก element ตัวแรกที่เจอ (primary->fallback) คืน True ถ้าคลิกได้"""
    loc = await first_present(page, selectors)
    if loc is None:
        return False
    await loc.click(timeout=timeout)
    return True
