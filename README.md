# all_ticket_bot

Bot จองตั๋วคอนเสิร์ตบน **AllTicket.com** (Angular SPA) ด้วย Playwright + Python — โครงสร้างอิงโปรเจคเก่า `playwright-ticket-booker` แต่ตัดให้ lean (ไม่มี Selenium hybrid / Queue-it เพราะ AllTicket ใช้ reCAPTCHA Enterprise ไม่ใช่ Akamai)

## ติดตั้ง

```bash
cd /Users/Pd/Desktop/allticket_bot/all_ticket_bot
uv sync --extra dev
uv run playwright install chromium
cp .env.example .env      # แล้วใส่ ALLTICKET_USERNAME / ALLTICKET_PASSWORD / ALLTICKET_MEMBERSHIP_KEY
```

## รัน

```bash
uv run main config/config.yaml
# หรือ
uv run main.py config/config.yaml
```

## flow การทำงาน (step1–11 ตาม docs/concert_plan.md)

1. เปิด `concert_link`
2. กดปุ่ม "Register / Log In"
3. กรอก email/password (จาก `.env`) + Sign in
4. รอถึงเวลา (`in_que_by`) → refresh จนเจอปุ่มซื้อ แล้วกด
   - **รอบเดียว**: รอ `COMING SOON` กลายเป็น `BUY NOW` แล้วกด
   - **หลายรอบ**: เลือกรูปปุ่ม BUY ในตารางที่ตรง `concert_location` + `concert_date`
5. ตอบคำถาม (**คนทำเอง** — human-in-loop; ถ้าไม่มีก็ข้าม)
6. ติ๊ก checkbox + confirm (อัตโนมัติ best-effort; ถ้าไม่มีก็ข้าม)
7. กรอก membership key + confirm (เฉพาะ `buyer_level: membership`)
8. เลือกโซนตาม `priority_zone`
9. เลือกที่นั่งตาม `priority_seat` + `target_ticket_quantity` (fallback `seat_strategy`)
10. ติ๊ก consent checkbox
11. กด Booking → **เปิด browser ค้างไว้** ให้คนกรอกข้อมูล/ชำระเงินเอง

> เจอ reCAPTCHA เมื่อไหร่ bot จะหยุดรอให้**คนแก้เอง** แล้วทำต่ออัตโนมัติ

## โครงสร้าง

```
src/
├── config.py              # pydantic config (key ตาม concert_plan.md)
├── main.py                # entry: setup logging + load config + run engine
├── core/
│   ├── engine.py          # dispatcher state-machine (detect state จาก DOM) + human-in-loop + keep-open
│   └── artifacts.py       # screenshot / html / trace
├── pages/
│   ├── login.py           # step2–3
│   ├── concert.py         # step1, 4 (เปิดลิงก์ + รอ + กดซื้อ/perform)
│   ├── zone.py            # step8 (image-map area)
│   └── seat.py            # step9–11 (เลือกที่นั่ง + consent + Booking)
├── strategies/
│   └── seat_picker.py     # priority_seat → fallback seat_strategy
└── utils/
    ├── locators.py        # primary + fallback selector helpers
    ├── challenge.py       # detect reCAPTCHA
    ├── thai_date.py       # match วันที่ไทยในตาราง perform
    └── zone_matcher.py    # exact / pattern
```

## เทสต์

```bash
uv run pytest        # logic ล้วน (seat_picker / thai_date / zone_matcher) ไม่ต้องเปิดเว็บ
```

## หมายเหตุ / ข้อจำกัด

- selector อิงจาก HTML snapshot ใน `docs/concert_plan.md` — ถ้าเว็บจริงเปลี่ยนโครงสร้าง อาจต้อง fine-tune (ใช้ class semantic เช่น `.rfPerform`, `.seat`, `#email-login` ไม่พึ่ง `_ngcontent-cXX` ที่ Angular gen ใหม่ทุก build)
- การ map ชื่อที่นั่ง = `td.header-row` (ชื่อแถว) + ลำดับคอลัมน์ (1-based) เช่น `BF2`
- ขั้น confirm ของ step6/step7 ไม่มี HTML ตัวอย่างชัด → ใช้ generic confirm selector + human fallback
- credential ห้าม commit — เก็บใน `.env` (อยู่ใน `.gitignore` แล้ว)
