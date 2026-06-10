from __future__ import annotations

import logging

from playwright.async_api import Page

from src.config import BookingConfig
from src.utils.locators import click_first, first_present, first_visible

logger = logging.getLogger(__name__)


class LoginPage:
    """หน้าเข้าสู่ระบบ AllTicket (modal บน SPA)

    step2: กดปุ่ม "Register / Log In" เปิด modal
    step3: กรอก email + password แล้วกด Sign in
    ใช้ persistent profile -> ถ้า login ค้างอยู่แล้วจะข้ามขั้นนี้
    """

    # ปุ่มเปิด modal login (มุมขวาบน)
    LOGIN_LINK = [
        "a.atk-size-3",
        "a:has-text('Register / Log In')",
        "a:has-text('Log In')",
    ]
    EMAIL = ["#email-login", "input[name='email'][type='email']", "input[type='email']"]
    PASSWORD = ["#password-login", "input[name='password'][type='password']", "input[type='password']"]
    SUBMIT = [
        "button.signin-button",
        "app-login button[type='submit']",
        "button:has-text('Sign in')",
    ]
    # หลัง login สำเร็จ ปุ่ม login หาย (มีเมนู account แทน) — ใช้เป็น indicator
    LOGGED_IN_INDICATOR = [
        "a:has-text('Log Out')",
        "a:has-text('Logout')",
        ".user-profile",
        "a[href*='logout']",
    ]

    def __init__(self, page: Page, config: BookingConfig):
        self.page = page
        self.config = config

    async def is_logged_in(self) -> bool:
        """login อยู่ = มีเมนู account/logout และไม่มีปุ่ม 'Register / Log In' ให้กด"""
        if await first_present(self.page, self.LOGGED_IN_INDICATOR) is not None:
            return True
        # ถ้ายังเห็นปุ่ม login ชัดเจน = ยังไม่ได้ login
        return await first_visible(self.page, self.LOGIN_LINK) is None

    async def login(self) -> None:
        """กดเปิด modal -> กรอก credential -> กด Sign in (best-effort; reCAPTCHA ให้คนทำ)"""
        if await self.is_logged_in():
            logger.info("Already logged in — skipping login")
            return

        logger.info("Step 2: open login modal")
        if not await click_first(self.page, self.LOGIN_LINK):
            logger.warning("ไม่เจอปุ่ม 'Register / Log In' — อาจ login อยู่แล้ว/หน้ายังโหลดไม่เสร็จ")
            return

        # รอ modal (ฟอร์ม render ด้วย Angular)
        try:
            await self.page.wait_for_selector(", ".join(self.EMAIL), state="visible", timeout=10000)
        except Exception:
            logger.warning("Login form ไม่โผล่ — ให้คนกรอกเอง")
            return

        logger.info("Step 3: fill credentials + sign in")
        await self._fill_credentials()
        await click_first(self.page, self.SUBMIT)

    async def _fill_credentials(self) -> None:
        username = self.config.membership.username
        password = self.config.membership.password
        if username:
            field = await first_visible(self.page, self.EMAIL)
            if field:
                await field.fill(username)
        if password:
            field = await first_visible(self.page, self.PASSWORD)
            if field:
                await field.fill(password)
