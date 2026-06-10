from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from playwright.async_api import BrowserContext, Page

from src.config import BookingConfig

logger = logging.getLogger(__name__)


class ArtifactCollector:
    def __init__(self, config: BookingConfig):
        self.config = config
        self.run_dir = Path("artifacts") / datetime.now().strftime("%Y%m%d_%H%M%S")
        self.run_dir.mkdir(parents=True, exist_ok=True)

    async def capture(self, page: Page, label: str) -> None:
        if self.config.logging.screenshot:
            path = self.run_dir / "screenshots" / f"{label}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                await page.screenshot(path=str(path), full_page=True)
                logger.debug(f"Screenshot saved: {path}")
            except Exception as e:
                logger.debug(f"Screenshot failed ({label}): {e}")

        if self.config.logging.save_html:
            path = self.run_dir / "html" / f"{label}.html"
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                path.write_text(await page.content(), encoding="utf-8")
                logger.debug(f"HTML saved: {path}")
            except Exception as e:
                logger.debug(f"HTML save failed ({label}): {e}")

    async def save_trace(self, context: BrowserContext) -> None:
        if self.config.artifact.trace:
            path = self.run_dir / "trace.zip"
            try:
                await context.tracing.stop(path=str(path))
                logger.info(f"Trace saved: {path}")
            except Exception as e:
                logger.debug(f"Trace save failed: {e}")
