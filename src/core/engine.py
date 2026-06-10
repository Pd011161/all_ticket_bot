from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from playwright.async_api import BrowserContext, Page, async_playwright

from src.config import (
    BookingConfig,
    BrowserConfig,
    BuyerLevel,
    ConcertSessionsStrategy,
    InQueueBy,
    SeatStrategy,
)
from src.core.artifacts import ArtifactCollector
from src.pages.concert import ConcertPage
from src.pages.login import LoginPage
from src.pages.seat import SeatPage
from src.pages.zone import ZonePage
from src.utils.challenge import is_captcha
from src.utils.locators import click_first, first_visible

logger = logging.getLogger(__name__)

_MAX_DISPATCH_STEPS = 100000  # กันลูปค้างถาวร (จริง ๆ จบด้วย success/manual stop)
_DISPATCH_TICK = 0.05  # หน่วงสั้น ๆ ระหว่าง step (critical path — สั้นไว้ให้ไว)
_HUMAN_TIMEOUT = 600.0  # วินาที — รอคนทำ (captcha/question/unknown) ก่อน re-prompt; ไม่ยอมแพ้
_CAPTCHA_TIMEOUT = 600.0  # วินาที — รอคนแก้ reCAPTCHA
_ROUND_POLL = 1.0  # poll ปุ่มซื้อจาก DOM
_ROUND_RELOAD_EVERY = 10.0  # reload หน้า concert เป็นระยะ เผื่อปุ่มเปิดฝั่ง server

# บล็อกเฉพาะ font/media เพื่อโหลดเร็วขึ้น (ไม่บล็อกรูป/JS -> ผังที่นั่ง/reCAPTCHA ยังเห็น)
_BLOCK_TYPES = {"font", "media"}

# ลด automation fingerprint (Chromium)
_STEALTH_ARGS = ["--disable-blink-features=AutomationControlled"]
_STEALTH_IGNORE = ["--enable-automation"]
_STEALTH_INIT_JS = "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"


async def _route_block(route) -> None:
    if route.request.resource_type in _BLOCK_TYPES:
        await route.abort()
    else:
        await route.continue_()


async def launch_stealth_context(p, browser: BrowserConfig) -> BrowserContext:
    """persistent Chromium context (lean) — ใช้ profile เดิม -> login ค้างข้ามรอบ + stealth พื้นฐาน"""
    launch_opts: dict = {
        "headless": browser.headless,
        "slow_mo": browser.slow_mo_ms,
        "locale": browser.locale,
        "timezone_id": browser.timezone_id,
        "args": [*_STEALTH_ARGS, *browser.extra_args],
        "ignore_default_args": _STEALTH_IGNORE,
    }
    if browser.viewport_width > 0 and browser.viewport_height > 0:
        launch_opts["viewport"] = {"width": browser.viewport_width, "height": browser.viewport_height}
    else:
        launch_opts["no_viewport"] = True

    logger.info(f"Launching Chromium | profile={browser.user_data_dir}")
    context = await p.chromium.launch_persistent_context(browser.user_data_dir, **launch_opts)
    context.set_default_timeout(browser.timeout_ms)
    context.set_default_navigation_timeout(browser.timeout_ms)
    if browser.stealth:
        await context.add_init_script(_STEALTH_INIT_JS)
    return context


class BookingEngine:
    def __init__(self, config: BookingConfig):
        self.config = config
        self.artifacts = ArtifactCollector(config)
        self._anchor: float | None = None  # จุดเริ่มจับเวลา fallback (ตั้งตอนเข้า dispatch)
        self._seat_fallback_announced = False
        self._tried_zones: set[str] = set()  # โซนที่ลองแล้วไม่มีที่นั่ง (วนหาโซนถัดไป)

    async def run(self) -> None:
        async with async_playwright() as p:
            context = await self._create_context(p)
            page = context.pages[0] if context.pages else await context.new_page()
            concert = ConcertPage(page, self.config)
            try:
                await self._step_login(page)
                await self._step_buy(page, concert)
                await self._drive_until_booked(page)
            except KeyboardInterrupt:
                logger.info("MANUAL_STOP")
            except Exception:
                logger.exception("Engine error — เปิด browser ค้างไว้ให้ตรวจสอบ")
            finally:
                await self.artifacts.save_trace(context)
                await self._keep_open(page)
                await context.close()

    async def _create_context(self, p) -> BrowserContext:
        context = await launch_stealth_context(p, self.config.browser)
        if self.config.browser.block_resources:
            await context.route("**/*", _route_block)
        if self.config.artifact.trace:
            await context.tracing.start(screenshots=True, snapshots=True)
        return context

    # ---------- step 1–3: login ----------
    async def _step_login(self, page: Page) -> None:
        login = LoginPage(page, self.config)
        await ConcertPage(page, self.config).open()  # step1
        await login.login()  # step2–3 (ข้ามถ้า login ค้างอยู่แล้ว)
        # ถ้ามี reCAPTCHA ตอน login -> ให้คนแก้ก่อนทำต่อ
        await self._wait_out_captcha(page)
        await self.artifacts.capture(page, "after_login")

    # ---------- step 4: wait + buy ----------
    async def _step_buy(self, page: Page, concert: ConcertPage) -> None:
        logger.info(f"Step 4: buy (in_que_by={self.config.in_que_by.value})")
        dates = self._sessions()

        if self.config.in_que_by == InQueueBy.HUMAN:
            await self._human_wait_until_left_concert(page)
            return

        reload_every = _ROUND_RELOAD_EVERY
        poll = _ROUND_POLL
        if self.config.in_que_by == InQueueBy.TIME:
            await self._wait_until_clock(self.config.time_to_que)
            logger.info("ถึงเวลาแล้ว — รีเฟรชหน้าทันที 1 ครั้ง")
            await concert.open()  # refresh ทันทีหลังถึงเวลา ให้ได้ state ปุ่มล่าสุด
            reload_every = self.config.buy_refresh_interval_seconds  # แล้ว reload ถี่ตาม config
            poll = min(reload_every, 0.5)
            logger.info(f"เริ่มหาปุ่มซื้อ — reload ทุก {reload_every}s (poll {poll}s)")

        # auto: refresh จนเจอ target แล้วกด — พลาด fallback ให้คนกดเอง
        try:
            target = await self._wait_for_buy_target(page, concert, dates, poll=poll, reload_every=reload_every)
            if target is None:
                logger.warning("ไม่เจอปุ่มซื้อ — fallback ให้คนกดเอง")
                await self._human_wait_until_left_concert(page)
                return
            await concert.click_target(target)
            await self.artifacts.capture(page, "after_buy_click")
        except Exception as e:
            logger.warning(f"กดซื้อ auto ไม่สำเร็จ: {e} — fallback ให้คนกดเอง")
            await self._human_wait_until_left_concert(page)

    async def _wait_for_buy_target(
        self, page: Page, concert: ConcertPage, dates: list[str],
        poll: float = _ROUND_POLL, reload_every: float = _ROUND_RELOAD_EVERY,
    ):
        """รอจนปุ่มซื้อเปิด (BUY NOW / perform) — poll DOM ทุก `poll`s + reload หน้าทุก `reload_every`s"""
        waited = 0.0
        logged = False
        while True:
            target = await concert.find_buy_target(dates)
            if target is not None:
                return target
            if not logged:
                logger.info("ยังไม่เปิดขาย (COMING SOON / ยังไม่เจอ perform) — refresh รอ...")
                logged = True
            await asyncio.sleep(poll)
            waited += poll
            if waited >= reload_every:
                waited = 0.0
                await concert.open()

    # ---------- step 5–11: dispatcher ----------
    async def _drive_until_booked(self, page: Page) -> bool:
        """วน dispatcher: ตรวจ state จาก DOM -> auto ก่อน, unknown/พัง -> human-in-loop แล้ว auto ต่อ
        วน zone/seat ต่อเนื่องจนจองได้/manual stop (ไม่ยอมแพ้)
        """
        zone = ZonePage(page, self.config)
        seat = SeatPage(page, self.config)
        concert = ConcertPage(page, self.config)
        dates = self._sessions()
        self._anchor = time.monotonic()

        for _ in range(_MAX_DISPATCH_STEPS):
            t0 = time.monotonic()
            state = await self._detect_state(page)
            logger.info(f"[dispatch] state = {state} (detect {(time.monotonic() - t0) * 1000:.0f}ms)")
            try:
                if state == "captcha":
                    await self._wait_out_captcha(page)
                elif state == "perform":
                    await self._handle_perform(page, concert, dates)
                elif state == "question":
                    await self._human_wait(page, "ตอบคำถาม (step5)", "question")
                elif state == "zone":
                    if not await self._handle_zone(page, zone):
                        await asyncio.sleep(self.config.retry.retry_interval_seconds)
                elif state == "seats":
                    if await seat.book_seats_here(self._current_strategy()):
                        await self.artifacts.capture(page, "after_booking")
                        logger.info("BOOKING_SUCCESS — กรอกข้อมูลผู้ชม/ชำระเงิน (คน) ในหน้าต่างที่เปิดค้างไว้")
                        return True
                    await self._after_seat_fail(page, zone, seat)
                else:  # unknown
                    # อาจเป็นแค่หน้ากำลังโหลดระหว่าง transition -> รอให้ settle เป็น state จริงก่อน
                    if await self._wait_for_real_state(page) != "unknown":
                        continue
                    # ยัง unknown จริง -> ลอง auto-advance (membership/consent) ไม่ผ่านให้คนทำ
                    if not await self._try_auto_advance(page):
                        await self._human_wait(page, "ขั้นตอนที่ระบบไม่รู้จัก", "unknown")
            except Exception as e:
                logger.warning(f"Step '{state}' auto error: {e}")
                await self.artifacts.capture(page, f"error_{state}")
                await self._human_wait(page, f"ขั้น {state}", state)

            await asyncio.sleep(_DISPATCH_TICK)
        logger.warning("Reached max dispatch steps")
        return False

    async def _detect_state(self, page: Page) -> str:
        if await is_captcha(page):
            return "captcha"
        if await page.locator("svg.seat").count() > 0:
            return "seats"
        if await page.locator("map area[data-zone]").count() > 0:
            return "zone"
        if await page.locator("div.detail-question, .detail-question").count() > 0:
            return "question"
        # perform ตรวจท้าย ๆ (เผื่อรูป perform ค้างใน DOM บนหน้าถัดไป — state จริงด้านบนชนะก่อน)
        # เช็ค visible ของ "บล็อก" perform (render จาก text/table ไม่ขึ้นกับโหลดรูป) กัน false positive จาก section ที่ซ่อน
        block = page.locator(".row-layout").filter(has=page.locator("img.rfPerform"))
        if await block.count() > 0 and await block.first.is_visible():
            return "perform"
        return "unknown"

    async def _handle_perform(self, page: Page, concert: ConcertPage, dates: list[str]) -> None:
        """หน้าตาราง perform (เลือกสถานที่+วันแสดง) — คลิกรูป BUY ที่ตรง location+date"""
        target = await concert.find_buy_target(dates)
        if target is None:
            logger.warning(
                f"ไม่เจอ perform ที่ตรง location={self.config.concert_location} date={dates} "
                "— ตรวจ config concert_location/concert_date หรือเลือกเองในหน้าต่าง browser"
            )
            await self._human_wait(page, "เลือกรอบ/สถานที่ (perform)", "perform")
            return
        await concert.click_target(target)
        await self.artifacts.capture(page, "after_perform_click")
        # รอจนออกจากหน้า perform (ไป question/zone) กันคลิกซ้ำระหว่างหน้าถัดไปกำลังโหลด
        await self._wait_state_leaves(page, "perform")

    async def _wait_for_real_state(self, page: Page, timeout: float = 5.0) -> str:
        """รอหน้าโหลดจน state เป็นอย่างอื่นที่ไม่ใช่ unknown (กัน false alarm ระหว่าง transition)

        คืน state ที่ได้ — ยัง "unknown" ถ้าครบ timeout แล้วยังไม่เจอ state จริง
        """
        waited = 0.0
        while waited < timeout:
            st = await self._detect_state(page)
            if st != "unknown":
                return st
            await asyncio.sleep(0.1)
            waited += 0.1
        return "unknown"

    async def _wait_state_leaves(self, page: Page, state: str, timeout: float = 8.0) -> None:
        """รอจน state ปัจจุบันเปลี่ยนไปจาก `state` (หลังคลิกที่นำไปหน้าถัดไป) กันคลิกซ้ำระหว่างหน้าโหลด

        เช็คทันทีก่อน (ไม่หน่วงนำ) + poll ถี่ 50ms ให้ตอบสนองไวบน critical path
        """
        waited = 0.0
        while waited < timeout:
            if page.is_closed() or await self._detect_state(page) != state:
                return
            await asyncio.sleep(0.05)
            waited += 0.05

    async def _handle_zone(self, page: Page, zone: ZonePage) -> bool:
        """เลือกโซนถัดไปใน priority ที่ยังไม่ลอง; ถ้าลองครบแล้ว reset เริ่มใหม่ (continuous retry)"""
        remaining = [z for z in self.config.priority_zone if z not in self._tried_zones]
        if not remaining and self.config.priority_zone:
            logger.info("ลองครบทุกโซนใน priority แล้ว — เริ่มวนใหม่ (ที่นั่งอาจหลุดมาว่าง)")
            self._tried_zones.clear()
        if await zone.select_priority_zone(exclude=self._tried_zones):
            # รอจนออกจากหน้า zone (ไป seats) กันคลิกโซนเดิมซ้ำระหว่างหน้า seat กำลังโหลด
            await self._wait_state_leaves(page, "zone")
            return True
        logger.info(f"ยังเลือกโซนไม่ได้ (zones บนผัง: {await zone.available_zones()}) — retry")
        return False

    async def _after_seat_fail(self, page: Page, zone: ZonePage, seat: SeatPage) -> None:
        """ที่นั่งในโซนนี้ไม่ว่าง -> mark โซนนี้ว่าลองแล้ว แล้วกลับไปหน้าเลือกโซน"""
        last = getattr(zone, "last_selected", None)
        if last:
            self._tried_zones.add(last)
            logger.info(f"โซน {last} ไม่มีที่นั่ง — กลับไปเลือกโซนอื่น")
        try:
            await page.go_back(wait_until="domcontentloaded")
        except Exception:
            pass

    # ---------- best-effort auto-advance (step6 consent / step7 membership) ----------
    async def _try_auto_advance(self, page: Page) -> bool:
        """พยายามผ่านขั้น membership (step7) / consent กลางทาง (step6) อัตโนมัติ คืน True ถ้าทำอะไรไป"""
        acted = False
        # step7: membership key
        if self.config.buyer_level == BuyerLevel.MEMBERSHIP and self.config.membership.membership_key:
            inp = await first_visible(page, ["input[type='text']", "input[type='tel']", "input:not([type])"])
            if inp is not None and not (await inp.input_value()):
                logger.info("Step 7: fill membership key + confirm")
                await inp.fill(self.config.membership.membership_key)
                acted = await self._click_confirm(page) or acted
        # step6: consent checkbox + confirm (ติ๊กแล้วกดยืนยัน)
        checkbox = await first_visible(page, ["input[type='checkbox']:not(:checked)"])
        if checkbox is not None:
            logger.info("Step 6: tick checkbox + confirm")
            try:
                await checkbox.check(force=True)
            except Exception:
                pass
            acted = await self._click_confirm(page) or acted
        return acted

    async def _click_confirm(self, page: Page) -> bool:
        return await click_first(
            page,
            [
                "button:has-text('Confirm')",
                "button:has-text('ยืนยัน')",
                "button:has-text('ตกลง')",
                "button:has-text('OK')",
                "button[type='submit']",
            ],
            timeout=2000,
        )

    # ---------- human-in-loop helpers ----------
    async def _human_wait(self, page: Page, label: str, state: str) -> bool:
        """log บอกชัดให้คนทำ แล้วรอจน state เปลี่ยน (คนทำเสร็จ) ค่อยให้ bot auto ต่อ"""
        logger.warning("=" * 60)
        logger.warning(f">>> 🙋 HUMAN IN LOOP — กรุณาทำขั้น '{label}' เองในหน้าต่าง browser")
        logger.warning(">>> พอทำเสร็จ bot จะทำขั้นถัดไปต่อให้เอง")
        logger.warning("=" * 60)
        await self.artifacts.capture(page, f"human_{state}")
        waited = 0.0
        while waited < _HUMAN_TIMEOUT:
            await asyncio.sleep(2)
            waited += 2
            if page.is_closed() or await self._detect_state(page) != state:
                logger.info(f"'{label}' เสร็จแล้ว — bot ทำต่ออัตโนมัติ")
                return True
        logger.warning(f"'{label}' ยังไม่เสร็จในเวลา — รอต่อ (browser ยังเปิดอยู่)")
        return False

    async def _human_wait_until_left_concert(self, page: Page) -> None:
        """รอคนกดปุ่มซื้อ/BUY เอง จนออกจากหน้า concert (เจอ zone/seat/question)"""
        logger.warning("=" * 60)
        logger.warning(">>> 🙋 HUMAN IN LOOP — กรุณากดปุ่มซื้อ/BUY เอง ในหน้าต่าง browser")
        logger.warning("=" * 60)
        await self.artifacts.capture(page, "human_buy")
        while not page.is_closed():
            if await self._detect_state(page) != "unknown":
                logger.info("ออกจากหน้า concert แล้ว — bot ทำต่อ")
                return
            await asyncio.sleep(1)

    async def _wait_out_captcha(self, page: Page) -> None:
        """ถ้ามี reCAPTCHA challenge -> ให้คนแก้เอง (bot ห้ามแตะ) แล้วรอจนผ่าน"""
        if not await is_captcha(page):
            return
        logger.warning("=" * 60)
        logger.warning(">>> เจอ reCAPTCHA — กรุณาแก้เอง (เลือกภาพ/ติ๊ก) ในหน้าต่าง browser, bot จะรอจนผ่าน")
        logger.warning("=" * 60)
        await self.artifacts.capture(page, "captcha_human")
        waited = 0.0
        while waited < _CAPTCHA_TIMEOUT:
            await asyncio.sleep(3)
            waited += 3
            if page.is_closed() or not await is_captcha(page):
                logger.info("reCAPTCHA passed — continuing")
                return
        logger.warning("reCAPTCHA ยังไม่ผ่านในเวลา — รอต่อ")

    async def _keep_open(self, page: Page) -> None:
        """ค้าง browser ไว้จนกว่าคนจะปิดหน้าต่างเอง หรือ Ctrl+C"""
        logger.info("Keeping browser open — ปิดหน้าต่าง browser หรือกด Ctrl+C เพื่อจบ")
        try:
            while not page.is_closed():
                await asyncio.sleep(2)
        except KeyboardInterrupt:
            pass

    # ---------- helpers ----------
    def _sessions(self) -> list[str]:
        if self.config.concert_sessions_strategy == ConcertSessionsStrategy.ONE_SESSION:
            return self.config.concert_date[:1]
        return list(self.config.concert_date)

    def _current_strategy(self) -> SeatStrategy:
        """เลือก seat strategy: ปกติใช้ step แรก; เกิน seat_strategy_fallback.timeout_min -> ใช้ fallback"""
        fb = self.config.seat_strategy_fallback
        if fb.timeout_min is not None and self._anchor is not None:
            if (time.monotonic() - self._anchor) >= fb.timeout_min * 60.0:
                if not self._seat_fallback_announced:
                    logger.info(f"Seat fallback strategy (เกิน {fb.timeout_min} นาที) -> {fb.strategy.value}")
                    self._seat_fallback_announced = True
                return fb.strategy
        steps = self.config.seat_strategy
        return steps[0].strategy if steps else SeatStrategy.ALL_TOGETHER

    async def _wait_until_clock(self, time_str: str | None) -> None:
        """รอจนถึงเวลานาฬิกา HH:MM (ตาม schedule.timezone) แล้วค่อยทำต่อ; เลยเวลาแล้วทำทันที"""
        if not time_str:
            logger.warning("in_que_by=time แต่ไม่ได้ตั้ง time_to_que — เริ่มทันทีเหมือน auto")
            return
        try:
            tz = ZoneInfo(self.config.schedule.timezone)
        except Exception:
            tz = ZoneInfo("Asia/Bangkok")
        raw = time_str.replace(".", ":").strip()
        try:
            parts = [int(x) for x in raw.split(":")]
            hh = parts[0]
            mm = parts[1] if len(parts) > 1 else 0
            ss = parts[2] if len(parts) > 2 else 0
        except (ValueError, IndexError):
            logger.warning(f"time_to_que '{time_str}' รูปแบบไม่ถูก (ต้อง HH:MM หรือ HH:MM:SS) — เริ่มทันที")
            return
        target = datetime.now(tz).replace(hour=hh, minute=mm, second=ss, microsecond=0)
        clock = f"{hh:02d}:{mm:02d}:{ss:02d}"
        now0 = datetime.now(tz)
        total = (target - now0).total_seconds()
        if total <= 0:
            logger.info(f"in_que_by=time — เวลา {clock} ผ่านมาแล้ว {abs(total):.0f}s — กดทันที")
            return
        logger.info(
            f"in_que_by=time — รอจนถึง {clock} ({self.config.schedule.timezone}) | "
            f"ตอนนี้ {now0:%H:%M:%S} | อีก {total:.0f}s"
        )

        last_log = time.monotonic()  # คุม cadence ของ log นับถอยหลัง (ลดหลั่นตามเวลาที่เหลือ)
        while True:
            remaining = (target - datetime.now(tz)).total_seconds()
            if remaining <= 0:
                logger.info(f"⏰ ถึงเวลา {clock} แล้ว — เริ่มกดซื้อ (ช้ากว่าเป้า {-remaining * 1000:.0f} ms)")
                return
            # cadence: ไกล log ทุก 30s, < 1 นาที ทุก 10s, < 10s ทุก 1s
            interval = 30 if remaining > 60 else 10 if remaining > 10 else 1
            now_m = time.monotonic()
            if now_m - last_log >= interval:
                logger.info(f"in_que_by=time — เหลืออีก {remaining:.0f}s (ถึง {clock})")
                last_log = now_m
            # ยิ่งใกล้ยิ่ง poll ถี่เพื่อความแม่น (< 2s ~ 50ms)
            if remaining < 2:
                await asyncio.sleep(min(remaining, 0.05))
            elif remaining < 10:
                await asyncio.sleep(0.25)
            else:
                await asyncio.sleep(min(remaining - 1, 2.0))
