from __future__ import annotations

import logging

from playwright.async_api import Page

from src.config import BookingConfig
from src.utils.zone_matcher import matches_zone

logger = logging.getLogger(__name__)


class ZonePage:
    """เลือกโซนจาก image-map (step8)

    <map name="Map26935"><area class="p_C1" data-zone="C1" shape="poly"> ...
    เลือกโซนแรกใน priority_zone ที่ match แล้วคลิก area นั้น (area ไม่มี bounding box -> JS click)
    """

    AREA = "map area[data-zone]"

    def __init__(self, page: Page, config: BookingConfig):
        self.page = page
        self.config = config
        self.last_selected: str | None = None  # โซนล่าสุดที่คลิก (engine ใช้ mark ว่าลองแล้ว)

    async def available_zones(self) -> list[str]:
        """คืนชื่อโซน (data-zone) ทั้งหมดบนผัง"""
        return await self.page.eval_on_selector_all(
            self.AREA,
            "els => els.map(e => e.getAttribute('data-zone')).filter(Boolean)",
        )

    async def select_priority_zone(self, exclude: set[str] | None = None) -> bool:
        """คลิกโซนแรกใน priority_zone ที่อยู่บนผังและยังไม่ถูก exclude คืน True ถ้าคลิกได้"""
        exclude = exclude or set()
        zones_on_map = await self.available_zones()
        if not zones_on_map:
            return False

        for wanted in self.config.priority_zone:
            if wanted in exclude:
                continue
            target = next(
                (z for z in zones_on_map if matches_zone(z, wanted, self.config.zone_matching_mode)),
                None,
            )
            if target is None:
                continue
            logger.info(f"Step 8: select zone {target}")
            await self.page.eval_on_selector(f'map area[data-zone="{target}"]', "el => el.click()")
            self.last_selected = wanted
            return True

        return False
