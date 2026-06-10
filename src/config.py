from __future__ import annotations

import os
from enum import Enum
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator


class BuyerLevel(str, Enum):
    NORMAL = "normal"
    MEMBERSHIP = "membership"


class ZoneMatchingMode(str, Enum):
    EXACT = "exact"
    PATTERN = "pattern"


class SeatStrategy(str, Enum):
    ALL_TOGETHER = "all_together"  # ติดกันทุกคน (แถวเดียวกัน คอลัมน์ต่อเนื่อง)
    MAX_TOGETHER = "max_together"  # ติดกันมากที่สุดเท่าที่ได้
    SPLIT_ALLOWED = "split_allowed"  # แยกได้ ขอแค่ครบจำนวน


class ConcertSessionsStrategy(str, Enum):
    ONE_SESSION = "one_session"  # ทำเฉพาะวันแรกใน concert_date
    ALL_SESSION = "all_session"  # วนทุกวันใน concert_date (default)


class InQueueBy(str, Enum):
    """วิธีกดปุ่มซื้อ/Buy (step4)"""

    AUTO = "auto"  # เจอปุ่ม BUY NOW / perform กดเลย (default)
    TIME = "time"  # รอจนถึง time_to_que แล้วเริ่ม refresh + กด
    HUMAN = "human"  # คนกดปุ่มซื้อเอง แล้ว bot ทำต่อ


class SeatStrategyStep(BaseModel):
    """seat_strategy fallback แต่ละ step — วนบนลงล่าง, ไป step ถัดไปเมื่อไม่สำเร็จ"""

    strategy: SeatStrategy = SeatStrategy.ALL_TOGETHER
    timeout_min: float | None = None  # นาที; None = ดู max_loop แทน
    max_loop: int | None = None  # None = ทำ 1 รอบแล้วไป step ถัดไป


class SeatStrategyFallbackConfig(BaseModel):
    """fallback สุดท้ายของ seat_strategy — เกิน timeout_min นาที จะใช้เฉพาะ strategy นี้วนจนได้บัตร"""

    strategy: SeatStrategy = SeatStrategy.SPLIT_ALLOWED
    timeout_min: float | None = None  # นาที (None = ไม่ใช้)


class BrowserConfig(BaseModel):
    # persistent profile: เก็บ cookie/login ข้ามรอบเหมือน Chrome ปกติ (login ค้างไว้ ไม่ต้อง login ซ้ำ)
    user_data_dir: str = ".browser_profile"
    headless: bool = False
    slow_mo_ms: int = 0  # หน่วงเวลาระหว่างแอ็กชัน (ดูการทำงานช้า ๆ ตอน debug)
    timeout_ms: int = 30000  # default timeout ของ action/navigation
    locale: str = "th-TH"
    timezone_id: str = "Asia/Bangkok"
    viewport_width: int = 0  # 0 = ใช้ขนาดหน้าต่างจริง (no viewport)
    viewport_height: int = 0
    extra_args: list[str] = Field(default_factory=list)  # launch args เพิ่มเติม
    block_resources: bool = True  # บล็อก font/media -> โหลดหน้าเร็วขึ้น (ไม่บล็อกรูป/JS)
    stealth: bool = True  # ซ่อน navigator.webdriver ลด fingerprint บอท


class MembershipConfig(BaseModel):
    username: str = ""
    password: str = ""
    membership_key: str = ""  # สำหรับขั้น "ใส่ membership key + ยืนยัน" (step7)


class ScheduleConfig(BaseModel):
    timezone: str = "Asia/Bangkok"


class RetryConfig(BaseModel):
    enabled: bool = True
    retry_interval_seconds: float = 1.0


class LoggingConfig(BaseModel):
    screenshot: bool = True
    save_html: bool = True


class ArtifactConfig(BaseModel):
    trace: bool = True


class FallbackConfig(BaseModel):
    allow_partial_quantity: bool = True


class BookingConfig(BaseModel):
    browser: BrowserConfig = Field(default_factory=BrowserConfig)

    # --- concert (step1, 4) ---
    concert_link: str
    # สถานที่ (venue) — เลือกรูปปุ่ม BUY ในตาราง perform ให้ตรง location (ว่าง = ไม่กรองสถานที่)
    concert_location: str | None = None
    # วันแสดงเรียงตาม priority — มีได้มากกว่า 1; วนตาม concert_sessions_strategy (ISO YYYY-MM-DD)
    concert_date: list[str] = Field(default_factory=list)
    concert_sessions_strategy: ConcertSessionsStrategy = ConcertSessionsStrategy.ALL_SESSION

    # --- buy (step4) ---
    in_que_by: InQueueBy = InQueueBy.AUTO
    time_to_que: str | None = None  # "HH:MM" หรือ "HH:MM:SS" (เฉพาะ in_que_by: time) เวลาเริ่ม refresh + กดซื้อ
    # ช่วงเวลา reload หน้า concert ตอนรอปุ่มซื้อเปิด (วินาที) — ถี่=ได้บัตรไว แต่เสี่ยง rate-limit/captcha ถ้าถี่เกิน
    buy_refresh_interval_seconds: float = 1.0

    @field_validator("time_to_que", mode="before")
    @classmethod
    def _normalize_time(cls, v):
        """YAML แปลงเวลาที่ไม่ใส่ quote เป็น int ฐาน 60 -> แปลงกลับเป็น string ให้เอง

        - "HH:MM"    -> H*60+M           (เช่น 23:32 -> 1412)
        - "HH:MM:SS" -> H*3600+M*60+S    (เช่น 23:35:58 -> 84958)
        ค่า >= 1440 (24*60) แยกได้ว่าเป็นรูปแบบมีวินาที — เวลาขายตั๋ว (ช่วงเย็น) เข้าเงื่อนไขนี้เสมอ
        """
        if isinstance(v, int):
            if v >= 1440:
                hh, rem = divmod(v, 3600)
                mm, ss = divmod(rem, 60)
                return f"{hh:02d}:{mm:02d}:{ss:02d}"
            hh, mm = divmod(v, 60)
            return f"{hh:02d}:{mm:02d}"
        return v

    # --- buyer (step7) ---
    buyer_level: BuyerLevel = BuyerLevel.NORMAL
    membership: MembershipConfig = Field(default_factory=MembershipConfig)

    # --- seats/zones (step8, 9) ---
    target_ticket_quantity: int = Field(default=1, ge=1, le=4)
    priority_zone: list[str] = Field(default_factory=list)
    zone_matching_mode: ZoneMatchingMode = ZoneMatchingMode.EXACT
    # priority_seat: qty=1 -> list[str]; qty>1 -> list[list[str]] (กลุ่มละ qty ตัว)
    priority_seat: list[str | list[str]] = Field(default_factory=list)
    # fallback หลัง priority_seat หมด — วน seat_strategy step (บนลงล่าง)
    seat_strategy: list[SeatStrategyStep] = Field(default_factory=lambda: [SeatStrategyStep()])
    seat_strategy_fallback: SeatStrategyFallbackConfig = Field(default_factory=SeatStrategyFallbackConfig)

    # --- misc ---
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    fallback: FallbackConfig = Field(default_factory=FallbackConfig)
    retry: RetryConfig = Field(default_factory=RetryConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    artifact: ArtifactConfig = Field(default_factory=ArtifactConfig)


def load_config(config_path: str | Path = "config/config.yaml") -> BookingConfig:
    # โหลด .env เข้าสู่ environment เอง -> รัน `uv run main` ได้เลยโดยไม่ต้องใส่ --env-file
    load_dotenv()

    path = Path(config_path)
    with path.open() as f:
        raw = yaml.safe_load(f) or {}

    # credentials/key เก็บความลับใน .env (override ค่าใน yaml ถ้ามี)
    env_map = {
        "username": os.getenv("ALLTICKET_USERNAME"),
        "password": os.getenv("ALLTICKET_PASSWORD"),
        "membership_key": os.getenv("ALLTICKET_MEMBERSHIP_KEY"),
    }
    if any(env_map.values()):
        membership = raw.setdefault("membership", {})
        for field, value in env_map.items():
            if value:
                membership[field] = value

    return BookingConfig(**raw)
