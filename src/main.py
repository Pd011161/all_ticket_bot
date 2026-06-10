from __future__ import annotations

import asyncio
import logging
import sys

from src.config import load_config
from src.core.engine import BookingEngine


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


def main() -> None:
    setup_logging()
    logger = logging.getLogger(__name__)

    config_path = sys.argv[1] if len(sys.argv) > 1 else "config/config.yaml"
    logger.info(f"Loading config from {config_path}")

    config = load_config(config_path)
    logger.info(f"Concert: {config.concert_link}")
    logger.info(f"Buyer level: {config.buyer_level.value}")
    dates = ", ".join(config.concert_date) or "(single show / BUY NOW)"
    logger.info(f"Dates (priority): {dates} | location: {config.concert_location or '(any)'}")
    logger.info(f"Quantity: {config.target_ticket_quantity} | in_que_by: {config.in_que_by.value}")

    engine = BookingEngine(config)
    asyncio.run(engine.run())


if __name__ == "__main__":
    main()
