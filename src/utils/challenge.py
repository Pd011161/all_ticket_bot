"""ตัวตรวจหน้า/กล่อง "ท้าทายบอท" (reCAPTCHA) — AllTicket ใช้ reCAPTCHA Enterprise ของ Google

reCAPTCHA ต้องให้คนแก้เองเสมอ (bot ห้ามแตะ) — engine จะรอจน challenge หายแล้วทำต่อ
"""
from __future__ import annotations

from playwright.async_api import Page

# reCAPTCHA challenge ที่ "เด้งขึ้นมาให้เลือกภาพ" (ไม่ใช่ badge มุมจอ) — มี iframe bframe
CAPTCHA_SELECTORS = [
    "iframe[src*='recaptcha/enterprise/bframe']",
    "iframe[src*='recaptcha/api2/bframe']",
    "iframe[title*='recaptcha challenge' i]",
]
CAPTCHA_MARKERS = (
    "ยืนยันว่าไม่ใช่บอท",
    "เลือกรูปภาพทั้งหมด",
    "select all images",
)


async def is_captcha(page: Page) -> bool:
    """มีหน้าต่าง reCAPTCHA challenge (ต้องเลือกภาพ) ที่ "มองเห็นได้" ไหม

    เช็คเฉพาะ bframe ที่ visible — checkbox badge ปกติ (anchor) ไม่นับเป็น challenge
    """
    for sel in CAPTCHA_SELECTORS:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0 and await loc.is_visible():
                return True
        except Exception:
            continue
    try:
        body = await page.locator("body").inner_text()
    except Exception:
        return False
    return any(m in body for m in CAPTCHA_MARKERS)


async def challenge_kind(page: Page) -> str | None:
    """คืน "captcha" ถ้าหน้านี้มี challenge ไม่งั้น None"""
    if await is_captcha(page):
        return "captcha"
    return None
