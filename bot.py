#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🛡️ VPN BRUTAL — ربات تلگرام + مینی‌اپ فروش VPN (Telegram Mini App / WebApp)

این ربات با همان دیتابیس SQLite سرور مینی‌اپ (`vpn_panel.db`) کار می‌کند؛
ساختار جدول‌ها، قیمت‌گذاری، کدهای تخفیف و تولید لینک اشتراک دقیقاً مثل
`server.py` است. اگر فایل دیتابیس وجود نداشته باشد، ربات خودش آن را با
همان اسکیمای پنل می‌سازد و به‌روز می‌کند.

اگر `WEBAPP_URL` (آدرس HTTPS مینی‌اپ) تنظیم شده باشد:
  • در منوی اصلی ربات دکمه «🚀 باز کردن مینی‌اپ فروشگاه» (WebAppInfo) نمایش داده می‌شود؛
  • منوی همیشگی کنار چت تلگرام (Chat Menu Button) به همان مینی‌اپ وصل می‌شود.

اجرا:
    export BOT_TOKEN="توکن BotFather"
    export ADMIN_TELEGRAM_ID="آیدی عددی شما در تلگرام"
    export WEBAPP_URL="https://example.com"
    export VPN_DB_PATH="/مسیر/به/vpn_panel.db"
    python bot.py

جزئیات کامل در README.md
"""

from __future__ import annotations

import os
import re
import html
import math
import uuid
import sqlite3
import logging
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:  # pragma: no cover - python-dotenv is optional at runtime
    pass

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    BotCommand,
    WebAppInfo,
    MenuButtonWebApp,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# --------------------------------------------------------------------------
# Configuration & constants (kept in sync with mini-apps/vpn-brutal/app.py)
# --------------------------------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("VPN_DB_PATH", "").strip() or os.path.join(BASE_DIR, "vpn_panel.db")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_ID_ENV = os.environ.get("ADMIN_TELEGRAM_ID", "").strip()
MARZBAN_USERNAME = os.environ.get("MARZBAN_USERNAME", "").strip()
MARZBAN_PASSWORD = os.environ.get("MARZBAN_PASSWORD", "").strip()
# HTTPS URL of the Telegram Mini App (e.g. https://vpn-brutal.example.com).
# When set, the bot shows a WebApp button in /start and /menu and sets the
# Telegram chat menu button to open the Mini App.
WEBAPP_URL = re.sub(r"\s+", "", os.environ.get("WEBAPP_URL", "")).rstrip("/")
MINI_APP_BUTTON_TEXT = "🚀 باز کردن مینی‌اپ فروشگاه"

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger("vpn-brutal-bot")

LOCATIONS = ["آلمان", "هلند", "فینلاند", "ترکیه", "امارات"]
PROTOCOLS = ["VLESS Reality", "VMess"]
SERVER_HOSTS = {
    "آلمان": "de1.vpnbrutal.ir",
    "هلند": "nl1.vpnbrutal.ir",
    "فینلاند": "fi1.vpnbrutal.ir",
    "ترکیه": "tr1.vpnbrutal.ir",
    "امارات": "ae1.vpnbrutal.ir",
}

MIN_DAYS, MAX_DAYS = 7, 365
MIN_GB, MAX_GB = 10, 500
MIN_DEVICES, MAX_DEVICES = 1, 5

DEFAULT_SETTINGS = {
    "price_per_gb": "1800",
    "price_per_day": "450",
    "device_fee": "15000",
    "card_number": "6219-8619-4821-7045",
    "card_holder": "علی رضایی",
    "bot_token": "",
    "panel_api_url": "",
    "admin_pin": "1234",
    "bot_username": "@VpnBrutalBot",
    "admin_telegram_id": "",
}

PLANS_SEED = [
    ("economic", "اقتصادی", "برای مرور وب، شبکه‌های اجتماعی و استفاده روزمره.", 30, 30, 1,
     "آلمان", "VLESS Reality", 59000, "پرفروش", "lime"),
    ("gaming", "گیمینگ / پینگ پایین", "مسیر بهینه برای بازی آنلاین، بدون افت فریم و لگ.", 30, 75, 2,
     "فینلاند", "VLESS Reality", 149000, "پینگ ~18ms", "blue"),
    ("pro", "نامحدود / حرفه‌ای", "برای مصرف سنگین، خانواده و دانلود حجم بالا.", 90, 300, 5,
     "هلند", "VLESS Reality", 549000, "بهترین ارزش", "yellow"),
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS plans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT UNIQUE,
  name TEXT NOT NULL,
  tagline TEXT DEFAULT '',
  days INTEGER NOT NULL,
  gb INTEGER NOT NULL,
  devices INTEGER NOT NULL DEFAULT 1,
  location TEXT NOT NULL DEFAULT 'آلمان',
  protocol TEXT NOT NULL DEFAULT 'VLESS Reality',
  price_toman INTEGER NOT NULL,
  badge TEXT DEFAULT '',
  accent TEXT DEFAULT 'lime',
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS coupons (
  code TEXT PRIMARY KEY,
  percent INTEGER NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT DEFAULT '',
  telegram_id TEXT DEFAULT '',
  phone TEXT DEFAULT '',
  contact TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tracking_code TEXT UNIQUE NOT NULL,
  source TEXT NOT NULL DEFAULT 'web',
  user_id INTEGER,
  user_contact TEXT NOT NULL,
  plan_id INTEGER,
  plan_name TEXT NOT NULL,
  days INTEGER NOT NULL,
  gb INTEGER NOT NULL,
  devices INTEGER NOT NULL DEFAULT 1,
  location TEXT NOT NULL,
  protocol TEXT NOT NULL DEFAULT 'VLESS Reality',
  price_toman INTEGER NOT NULL,
  coupon_code TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending',
  sub_link TEXT DEFAULT '',
  vless_link TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  expires_at TEXT,
  used_gb REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_orders_contact ON orders(user_contact);
CREATE INDEX IF NOT EXISTS idx_orders_tracking ON orders(tracking_code);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
"""

DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
FA_MAP = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
TG_USERNAME_RE = re.compile(r"^@[A-Za-z0-9_]{3,32}$")
TRACKING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

# --------------------------------------------------------------------------
# Time / number helpers
# --------------------------------------------------------------------------


def utcnow():
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        try:
            d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except Exception:
            return None


def to_ascii_digits(value):
    return str(value).translate(DIGIT_MAP)


def fa_digits(value):
    return str(value).translate(FA_MAP)


def fa_int(n):
    try:
        n = int(round(float(n)))
    except Exception:
        return "۰"
    return fa_digits(f"{n:,}".replace(",", "٬"))


def fa_dec(n):
    """Persian number with up to 2 decimals (e.g. 37.5 → ۳۷٫۵)."""
    try:
        v = float(n)
    except Exception:
        return "۰"
    if abs(v - round(v)) < 0.005:
        return fa_int(v)
    s = f"{v:,.2f}".rstrip("0").rstrip(".").replace(",", "٬").replace(".", "٫")
    return fa_digits(s)


def parse_int(value, lo=None, hi=None, default=None):
    if value is None or value == "" or isinstance(value, bool):
        return default
    try:
        s = to_ascii_digits(str(value)).strip().replace("٬", "").replace(",", "")
        if not re.fullmatch(r"[+-]?\d+(\.0+)?", s):
            return default
        n = int(float(s))
    except Exception:
        return default
    if lo is not None and n < lo:
        return default
    if hi is not None and n > hi:
        return default
    return n


def gregorian_to_jalali(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        (365 * gy)
        + ((gy2 + 3) // 4)
        - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400)
        - 80
        + gd
        + g_d_m[gm - 1]
    )
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


def fa_date(iso_str):
    d = parse_iso(iso_str)
    if not d:
        return "—"
    jy, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
    return fa_digits(f"{jy}/{jm:02d}/{jd:02d}")


def fa_datetime(iso_str):
    d = parse_iso(iso_str)
    if not d:
        return "—"
    jy, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
    return fa_digits(f"{jy}/{jm:02d}/{jd:02d} {d.hour:02d}:{d.minute:02d}")


def esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


# --------------------------------------------------------------------------
# Contact / links / provisioning
# --------------------------------------------------------------------------


def normalize_contact(raw):
    if raw is None:
        return None
    c = re.sub(r"\s+", "", str(raw).strip())
    c = to_ascii_digits(c)
    if not c:
        return None
    if c.startswith("@"):
        c = "@" + c[1:].lower()
        return c if TG_USERNAME_RE.match(c) else None
    c = re.sub(r"[\-()]", "", c)
    if re.fullmatch(r"\+?\d{7,15}", c):
        return c
    if re.fullmatch(r"tg_\d{1,20}", c):
        return c
    return None


def contact_for_telegram_user(user):
    username = (getattr(user, "username", None) or "").strip().lstrip("@")
    if username and re.fullmatch(r"[A-Za-z0-9_]{3,32}", username):
        return "@" + username.lower()
    return f"tg_{user.id}"


def placeholder_links(tracking_code, location, panel_url=""):
    uid = str(uuid.uuid5(uuid.NAMESPACE_URL, "vpnbrutal:" + str(tracking_code).lower()))
    host = SERVER_HOSTS.get(location, "de1.vpnbrutal.ir")
    vless = (
        f"vless://{uid}@{host}:443?encryption=none&security=reality"
        f"&sni=www.cloudflare.com&fp=chrome&type=tcp&flow=xtls-rprx-vision#VPN-BRUTAL-{tracking_code}"
    )
    base = (panel_url or "").strip().rstrip("/")
    if not re.match(r"^https?://", base):
        base = "https://sub.vpnbrutal.ir"
    sub = f"{base}/sub/{tracking_code}"
    return sub, vless


def provision_subscription(order_row, settings, expires_override=None):
    """Return (sub_link, vless_link).

    If ``panel_api_url`` is set and Marzban credentials are in the environment,
    a best-effort Marzban user is created. Any failure falls back to
    deterministic placeholder links so checkout never breaks.
    """
    tracking = order_row["tracking_code"]
    location = order_row["location"]
    url = (settings.get("panel_api_url") or "").strip().rstrip("/")
    sub, vless = placeholder_links(tracking, location, url)
    if not (url.startswith("http") and MARZBAN_USERNAME and MARZBAN_PASSWORD):
        return sub, vless
    try:
        import requests

        tok = requests.post(
            f"{url}/api/admin/token",
            data={"username": MARZBAN_USERNAME, "password": MARZBAN_PASSWORD},
            timeout=5,
        )
        if tok.status_code != 200:
            return sub, vless
        token = tok.json().get("access_token")
        if not token:
            return sub, vless
        uname = "vpn_" + re.sub(r"[^A-Za-z0-9]", "", tracking).lower()
        expire_dt = (
            expires_override
            or parse_iso(order_row["expires_at"])
            or (utcnow() + timedelta(days=int(order_row["days"] or 30)))
        )
        payload = {
            "username": uname,
            "proxies": {"vless": {"flow": "xtls-rprx-vision"}},
            "inbounds": {"vless": ["VLESS TCP REALITY"]},
            "expire": int(expire_dt.timestamp()),
            "data_limit": int(order_row["gb"]) * (1024 ** 3),
            "data_limit_reset_strategy": "no_reset",
            "status": "active",
        }
        r = requests.post(
            f"{url}/api/user",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
            timeout=5,
        )
        if r.status_code in (200, 201):
            data = r.json()
            real_sub = data.get("subscription_url") or ""
            links = data.get("links") or []
            if real_sub:
                if real_sub.startswith("/"):
                    real_sub = url + real_sub
                return real_sub, (links[0] if links else vless)
    except Exception as exc:  # pragma: no cover - network best-effort
        logger.warning("Marzban provisioning failed, using placeholder links: %s", exc)
    return sub, vless


# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------


def connect():
    d = os.path.dirname(os.path.abspath(DB_PATH))
    if d:
        os.makedirs(d, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def transaction(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise


def init_db():
    conn = connect()
    try:
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass
        conn.executescript(SCHEMA_SQL)
        existing_settings = {r["key"] for r in conn.execute("SELECT key FROM settings")}
        existing_plans = conn.execute("SELECT COUNT(*) AS c FROM plans").fetchone()["c"]
        existing_coupons = conn.execute("SELECT COUNT(*) AS c FROM coupons").fetchone()["c"]
        if (
            all(k in existing_settings for k in DEFAULT_SETTINGS)
            and existing_plans > 0
            and existing_coupons > 0
        ):
            return
        with transaction(conn):
            for k, v in DEFAULT_SETTINGS.items():
                conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
            # Mark the database as initialised so the mini-app backend never
            # injects demo users/orders into a bot-created (production) database.
            conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('seeded','1')")
            if existing_plans == 0:
                for p in PLANS_SEED:
                    conn.execute(
                        "INSERT INTO plans(slug,name,tagline,days,gb,devices,location,protocol,price_toman,badge,accent,active) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,1)",
                        p,
                    )
            if existing_coupons == 0:
                conn.execute(
                    "INSERT OR IGNORE INTO coupons(code,percent,active,created_at) VALUES(?,?,1,?)",
                    ("WELCOME20", 20, iso(utcnow() - timedelta(days=20))),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO coupons(code,percent,active,created_at) VALUES(?,?,1,?)",
                    ("YALDA15", 15, iso(utcnow() - timedelta(days=10))),
                )
    finally:
        conn.close()


def get_settings(conn):
    s = dict(DEFAULT_SETTINGS)
    for r in conn.execute("SELECT key, value FROM settings"):
        if r["key"] != "seeded":
            s[r["key"]] = r["value"]
    return s


def int_setting(s, key, default):
    v = parse_int(s.get(key), 0, 10 ** 9, default)
    return default if v is None else v


def admin_ids():
    ids = set()
    if ADMIN_ID_ENV and re.fullmatch(r"\d+", ADMIN_ID_ENV):
        ids.add(ADMIN_ID_ENV)
    try:
        conn = connect()
        try:
            s = get_settings(conn)
            v = to_ascii_digits(str(s.get("admin_telegram_id") or "")).strip()
            if re.fullmatch(r"\d+", v):
                ids.add(v)
        finally:
            conn.close()
    except Exception:
        pass
    return ids


def is_admin(user_id):
    return str(user_id) in admin_ids()


def list_plans(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM plans WHERE active=1 ORDER BY id ASC")]


def get_plan(conn, plan_id):
    row = conn.execute("SELECT * FROM plans WHERE id=? AND active=1", (plan_id,)).fetchone()
    return dict(row) if row else None


def generate_tracking_code(conn):
    for _ in range(25):
        code = "VPN-" + "".join(secrets.choice(TRACKING_ALPHABET) for _ in range(6))
        if not conn.execute("SELECT 1 FROM orders WHERE tracking_code=?", (code,)).fetchone():
            return code
    return "VPN-" + uuid.uuid4().hex[:8].upper()


# --------------------------------------------------------------------------
# Orders: pricing, creation, lookup, approval
# --------------------------------------------------------------------------


def custom_subtotal(days, gb, devices, settings):
    return (
        int(days) * int_setting(settings, "price_per_day", 450)
        + int(gb) * int_setting(settings, "price_per_gb", 1800)
        + max(0, int(devices) - 1) * int_setting(settings, "device_fee", 15000)
    )


def draft_totals(draft):
    subtotal = int(draft.get("subtotal") or 0)
    percent = int(draft.get("percent") or 0)
    discount = ((subtotal * percent + 50) // 100) if percent else 0
    return subtotal, discount, max(0, subtotal - discount)


def create_order_from_draft(conn, draft, tg_user):
    """Create a pending telegram order from a draft and return a result dict."""
    settings = get_settings(conn)
    now = utcnow()

    if draft.get("plan_id"):
        plan = get_plan(conn, int(draft["plan_id"]))
        if not plan:
            return {"error": "پلن انتخابی پیدا نشد یا غیرفعال شده است. دوباره از منو شروع کن."}
        days = int(plan["days"])
        gb = int(plan["gb"])
        devices = int(plan["devices"])
        location = plan["location"]
        protocol = plan["protocol"]
        plan_name = plan["name"]
        plan_ref = int(plan["id"])
        subtotal = int(plan["price_toman"])
    else:
        days = parse_int(draft.get("days"), MIN_DAYS, MAX_DAYS)
        gb = parse_int(draft.get("gb"), MIN_GB, MAX_GB)
        devices = parse_int(1 if draft.get("devices") in (None, "") else draft.get("devices"), MIN_DEVICES, MAX_DEVICES)
        location = str(draft.get("location") or "آلمان")
        protocol = str(draft.get("protocol") or "VLESS Reality")
        if not days or not gb or not devices:
            return {"error": "مشخصات پلن کامل نیست. دوباره از منو شروع کن."}
        if location not in LOCATIONS or protocol not in PROTOCOLS:
            return {"error": "لوکیشن یا پروتکل انتخاب‌شده معتبر نیست."}
        plan_name = "پلن سفارشی"
        plan_ref = None
        subtotal = custom_subtotal(days, gb, devices, settings)

    coupon_code = ""
    percent = 0
    raw_coupon = str(draft.get("coupon") or "").strip().upper()
    if raw_coupon:
        crow = conn.execute(
            "SELECT * FROM coupons WHERE UPPER(code)=? AND active=1", (raw_coupon,)
        ).fetchone()
        if not crow:
            return {"error": "کد تخفیف معتبر نیست؛ دوباره بفرست یا «بدون کد تخفیف» را بزن."}
        coupon_code = crow["code"]
        percent = int(crow["percent"])

    discount = ((subtotal * percent + 50) // 100) if percent else 0
    total = max(0, subtotal - discount)

    contact = contact_for_telegram_user(tg_user)
    tg_id = str(tg_user.id)
    username = ("@" + tg_user.username.lower()) if getattr(tg_user, "username", None) else ""
    tracking = generate_tracking_code(conn)
    sub_link, vless_link = placeholder_links(tracking, location, settings.get("panel_api_url") or "")

    with transaction(conn):
        urow = conn.execute("SELECT * FROM users WHERE telegram_id=?", (tg_id,)).fetchone()
        if not urow:
            urow = conn.execute("SELECT * FROM users WHERE LOWER(contact)=LOWER(?)", (contact,)).fetchone()
        if urow:
            user_id = urow["id"]
            if not urow["telegram_id"]:
                conn.execute("UPDATE users SET telegram_id=? WHERE id=?", (tg_id, user_id))
        else:
            cur = conn.execute(
                "INSERT INTO users(username,telegram_id,phone,contact,status,created_at) VALUES(?,?,?,?,?,?)",
                (username or (contact if contact.startswith("@") else ""), tg_id, "", contact, "active", iso(now)),
            )
            user_id = cur.lastrowid

        cur = conn.execute(
            "INSERT INTO orders(tracking_code,source,user_id,user_contact,plan_id,plan_name,days,gb,devices,"
            "location,protocol,price_toman,coupon_code,status,sub_link,vless_link,created_at,expires_at,used_gb) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                tracking, "telegram", user_id, contact, plan_ref, plan_name, days, gb, devices,
                location, protocol, total, coupon_code, "pending", sub_link, vless_link,
                iso(now), None, 0,
            ),
        )
        order_id = cur.lastrowid

    return {
        "order_id": order_id,
        "tracking_code": tracking,
        "plan_name": plan_name,
        "days": days,
        "gb": gb,
        "devices": devices,
        "location": location,
        "protocol": protocol,
        "price_toman": total,
        "subtotal": subtotal,
        "discount": discount,
        "coupon_code": coupon_code,
        "percent": percent,
        "card_number": settings.get("card_number", ""),
        "card_holder": settings.get("card_holder", ""),
    }


def get_order_by_code(conn, code):
    row = conn.execute(
        "SELECT * FROM orders WHERE UPPER(tracking_code)=UPPER(?)", (str(code or "").strip(),)
    ).fetchone()
    return row


def get_order_by_id(conn, order_id):
    return conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()


def get_user_for_order(conn, order_row):
    if not order_row or not order_row["user_id"]:
        return None
    row = conn.execute("SELECT * FROM users WHERE id=?", (order_row["user_id"],)).fetchone()
    return row


def full_order_dict(row, now=None):
    """Same computed fields the panel lookup returns."""
    d = dict(row)
    now = now or utcnow()
    d["days"] = int(d["days"])
    d["gb"] = int(d["gb"])
    d["devices"] = int(d["devices"])
    d["price_toman"] = int(d["price_toman"])
    d["used_gb"] = float(d.get("used_gb") or 0)
    d["remaining_gb"] = max(0.0, round(d["gb"] - d["used_gb"], 2))
    if d["status"] == "approved":
        exp = parse_iso(d.get("expires_at"))
        if exp:
            rem = (exp - now).total_seconds()
            d["expired"] = rem <= 0
            d["remaining_days"] = 0 if rem <= 0 else max(1, int(math.ceil(rem / 86400)))
        else:
            d["expired"] = False
            d["remaining_days"] = 0
    else:
        d["expired"] = False
        d["remaining_days"] = None
        d["sub_link"] = ""
        d["vless_link"] = ""
    d["effective_status"] = "expired" if (d["status"] == "approved" and d.get("expired")) else d["status"]
    return d


def lookup(conn, raw_query):
    """Look up by tracking code or @username / phone. Returns (user, orders) or None."""
    raw = str(raw_query or "").strip()
    if not raw:
        return None
    now = utcnow()
    row = get_order_by_code(conn, raw)
    if row:
        user_row = get_user_for_order(conn, row)
        return (dict(user_row) if user_row else None), [full_order_dict(row, now)]

    c = normalize_contact(raw)
    if not c:
        c = normalize_contact("@" + raw.lstrip("@"))
    if not c:
        return None

    user_row = conn.execute("SELECT * FROM users WHERE LOWER(contact)=LOWER(?)", (c,)).fetchone()
    if not user_row and not c.startswith("@"):
        user_row = conn.execute(
            "SELECT * FROM users WHERE telegram_id != '' AND telegram_id=?", (c,)
        ).fetchone()
    if user_row:
        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (user_row["id"],)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM orders WHERE LOWER(user_contact)=LOWER(?) ORDER BY id DESC", (c,)
        ).fetchall()
    if not rows:
        return None
    return (dict(user_row) if user_row else None), [full_order_dict(r, now) for r in rows]


def approve_order(order_id):
    """Approve (or re-approve) an order. Returns (order_dict|None, outcome)."""
    conn = connect()
    try:
        row = get_order_by_id(conn, order_id)
        if not row:
            return None, "not_found"
        if row["status"] == "approved":
            return dict(row), "already_approved"
        settings = get_settings(conn)
        now = utcnow()
        expires = now + timedelta(days=int(row["days"]))
        sub, vless = provision_subscription(row, settings, expires_override=expires)
        with transaction(conn):
            conn.execute(
                "UPDATE orders SET status='approved', expires_at=?, sub_link=?, vless_link=?, used_gb=0 WHERE id=?",
                (iso(expires), sub, vless, order_id),
            )
            if row["user_id"]:
                conn.execute("UPDATE users SET status='active' WHERE id=?", (row["user_id"],))
        updated = get_order_by_id(conn, order_id)
        return dict(updated), "approved"
    finally:
        conn.close()


def reject_order(order_id):
    """Reject a pending order. Returns (order_dict|None, outcome)."""
    conn = connect()
    try:
        row = get_order_by_id(conn, order_id)
        if not row:
            return None, "not_found"
        if row["status"] == "approved":
            return dict(row), "cannot_reject_approved"
        if row["status"] == "rejected":
            return dict(row), "already_rejected"
        with transaction(conn):
            conn.execute("UPDATE orders SET status='rejected' WHERE id=?", (order_id,))
        updated = get_order_by_id(conn, order_id)
        return dict(updated), "rejected"
    finally:
        conn.close()


def pending_orders(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM orders WHERE status='pending' ORDER BY id DESC")]


def admin_stats(conn):
    now = utcnow()
    orders = [full_order_dict(r, now) for r in conn.execute("SELECT * FROM orders ORDER BY id DESC")]
    approved = [o for o in orders if o["status"] == "approved"]
    pending = [o for o in orders if o["status"] == "pending"]
    rejected = [o for o in orders if o["status"] == "rejected"]
    users_total = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    return {
        "revenue_total": sum(o["price_toman"] for o in approved),
        "revenue_pending": sum(o["price_toman"] for o in pending),
        "orders_total": len(orders),
        "orders_pending": len(pending),
        "orders_approved": len(approved),
        "orders_rejected": len(rejected),
        "web_orders": sum(1 for o in orders if o["source"] == "web"),
        "telegram_orders": sum(1 for o in orders if o["source"] == "telegram"),
        "active_subscriptions": sum(1 for o in approved if not o.get("expired")),
        "users_total": users_total,
        "traffic_sold_gb": sum(int(o["gb"]) for o in approved),
    }


# --------------------------------------------------------------------------
# Text formatting for Telegram
# --------------------------------------------------------------------------


def spec_line(draft_or_order):
    d = draft_or_order if isinstance(draft_or_order, dict) else dict(draft_or_order)
    return (
        f"{fa_int(d.get('days', 0))} روز • {fa_int(d.get('gb', 0))} گیگابایت • "
        f"{fa_int(d.get('devices', 1))} کاربر همزمان • {esc(d.get('location', ''))} • "
        f"<b>{esc(d.get('protocol', ''))}</b>"
    )


def webapp_enabled():
    """True when a valid HTTPS Mini App URL is configured."""
    return bool(WEBAPP_URL and WEBAPP_URL.startswith("https://"))


def webapp_button():
    """Inline WebApp button that opens the Mini App (None when WEBAPP_URL is unset)."""
    if not webapp_enabled():
        return None
    return InlineKeyboardButton(MINI_APP_BUTTON_TEXT, web_app=WebAppInfo(url=WEBAPP_URL))


def webapp_kb_row():
    btn = webapp_button()
    return [[btn]] if btn is not None else []


def main_menu_kb():
    rows = webapp_kb_row()
    rows.extend(
        [
            [
                InlineKeyboardButton("🛒 خرید پلن آماده", callback_data="m:plans"),
                InlineKeyboardButton("⚙️ ساخت پلن سفارشی", callback_data="m:custom"),
            ],
            [
                InlineKeyboardButton("📦 پیگیری اشتراک", callback_data="m:lookup"),
                InlineKeyboardButton("💳 ارسال رسید کارت‌به‌کارت", callback_data="m:receipt"),
            ],
            [InlineKeyboardButton("ℹ️ راهنما و پشتیبانی", callback_data="m:help")],
        ]
    )
    return InlineKeyboardMarkup(rows)


def back_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🏠 منوی اصلی", callback_data="m:main")]])


def cancel_kb():
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🏠 منوی اصلی", callback_data="m:main")],
        ]
    )


def main_text():
    try:
        conn = connect()
        try:
            s = get_settings(conn)
        finally:
            conn.close()
    except Exception:
        s = dict(DEFAULT_SETTINGS)
    ppg = fa_int(int_setting(s, "price_per_gb", 1800))
    ppd = fa_int(int_setting(s, "price_per_day", 450))
    df = fa_int(int_setting(s, "device_fee", 15000))
    app_line = (
        f"{MINI_APP_BUTTON_TEXT} — خرید، پیگیری اشتراک، تمدید و پنل ادمین داخل تلگرام (دکمه زیر)\n"
        if webapp_enabled()
        else ""
    )
    return (
        "🛡️ <b>VPN بروتال</b> — فروشگاه اشتراک VPN\n\n"
        + app_line +
        "از دکمه‌های زیر انتخاب کن:\n"
        "🛒 <b>خرید پلن آماده</b> — پلن‌های اقتصادی، گیمینگ و حرفه‌ای\n"
        "⚙️ <b>ساخت پلن سفارشی</b> — انتخاب روز، حجم، تعداد کاربر، لوکیشن و پروتکل\n"
        "📦 <b>پیگیری اشتراک</b> — دیدن حجم و روز باقی‌مانده و لینک اتصال\n"
        "💳 <b>ارسال رسید کارت‌به‌کارت</b> — ارسال رسید به مدیر برای تایید سریع\n\n"
        f"<i>قیمت ساخت سفارشی: هر گیگ {ppg} تومان + هر روز {ppd} تومان + هر دستگاه اضافه {df} تومان</i>"
    )


def help_text():
    if webapp_enabled():
        app_help = (
            f"🚀 <b>مینی‌اپ فروشگاه:</b> دکمه «{MINI_APP_BUTTON_TEXT}» (یا دستور /app) مینی‌اپ تلگرام را باز می‌کند؛ "
            "خرید پلن آماده و سفارشی، «اشتراک من» با تمدید یک‌کلیک و پنل ادمین همان‌جاست. "
            "بعد از ثبت سفارش در مینی‌اپ، با دکمه «باز کردن ربات و ارسال رسید» همین‌جا برمی‌گردی و رسید را می‌فرستی.\n\n"
        )
    else:
        app_help = (
            "🚀 <b>مینی‌اپ فروشگاه:</b> هنوز تنظیم نشده است. مدیر باید آدرس HTTPS مینی‌اپ را در متغیر محیطی "
            "<code>WEBAPP_URL</code> بگذارد (یا در BotFather با /newapp معرفی کند) تا دکمه مینی‌اپ نمایش داده شود. "
            "همه خرید و پیگیری از همین منوی ربات هم در دسترس است.\n\n"
        )
    return (
        "ℹ️ <b>راهنمای خرید و فعال‌سازی</b>\n\n"
        + app_help +
        "۱. از منو <b>پلن آماده</b> را انتخاب کن یا <b>پلن سفارشی</b> بساز.\n"
        "۲. بعد از ثبت سفارش، <b>کد پیگیری</b> و مبلغ قابل پرداخت را می‌گیری.\n"
        "۳. مبلغ را به شماره کارت اعلام‌شده کارت‌به‌کارت کن.\n"
        "۴. دکمه <b>💳 ارسال رسید کارت‌به‌کارت</b> را بزن و عکس رسید (یا متن) را بفرست.\n"
        "۵. مدیر سفارش را تایید می‌کند و <b>لینک اشتراک + لینک VLESS</b> همین‌جا برایت ارسال می‌شود.\n\n"
        "📦 با <b>پیگیری اشتراک</b> می‌توانی با کد پیگیری یا آیدی @" + "username، حجم و روز باقی‌مانده و لینک‌ها را ببینی.\n\n"
        "🔑 دستورها: /start منو • /app مینی‌اپ فروشگاه • /lookup پیگیری • /receipt ارسال رسید • /id نمایش آیدی عددی تلگرام • /help راهنما\n"
        "مدیر: /admin آمار فروش • /pending سفارش‌های در انتظار"
    )


def plans_list_view(conn):
    plans = list_plans(conn)
    if not plans:
        return "هنوز پلنی ثبت نشده است.", back_kb()
    lines = ["🛒 <b>پلن‌های آماده</b> — یکی را انتخاب کن:"]
    buttons = []
    accent_icons = {"lime": "🟢", "yellow": "🟡", "blue": "🔵", "coral": "🔴"}
    for p in plans:
        icon = accent_icons.get(p.get("accent"), "🔹")
        lines.append(
            f"\n{icon} <b>{esc(p['name'])}</b> — <b>{fa_int(p['price_toman'])} تومان</b>\n"
            f"    {spec_line(p)}\n"
            f"    <i>{esc(p.get('tagline') or '')}</i>"
        )
        buttons.append(
            [InlineKeyboardButton(
                f"{p['name']} — {fa_int(p['price_toman'])} تومان",
                callback_data=f"plan:{int(p['id'])}",
            )]
        )
    buttons.append([InlineKeyboardButton("🏠 منوی اصلی", callback_data="m:main")])
    return "\n".join(lines), InlineKeyboardMarkup(buttons)


def plan_detail_view(conn, plan_id):
    p = get_plan(conn, plan_id)
    if not p:
        return "این پلن پیدا نشد یا غیرفعال شده است.", back_kb()
    text = (
        f"🧩 <b>{esc(p['name'])}</b>\n"
        f"<i>{esc(p.get('tagline') or '')}</i>\n\n"
        f"{spec_line(p)}\n"
        f"💰 مبلغ: <b>{fa_int(p['price_toman'])} تومان</b>"
        + (f"\n🏷 {esc(p.get('badge'))}" if p.get("badge") else "")
    )
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ خرید این پلن", callback_data=f"buyplan:{int(p['id'])}")],
            [InlineKeyboardButton("↩️ بازگشت به پلن‌ها", callback_data="m:plans")],
            [InlineKeyboardButton("🏠 منوی اصلی", callback_data="m:main")],
        ]
    )
    return text, kb


def draft_summary_text(draft):
    subtotal, discount, total = draft_totals(draft)
    lines = [
        "🧾 <b>پیش‌فاکتور سفارش</b>",
        f"پلن: <b>{esc(draft.get('plan_name', 'پلن سفارشی'))}</b>",
        f"مدت: <b>{fa_int(draft.get('days', 0))} روز</b>",
        f"حجم: <b>{fa_int(draft.get('gb', 0))} گیگابایت</b>",
        f"کاربر همزمان: <b>{fa_int(draft.get('devices', 1))} دستگاه</b>",
        f"لوکیشن: <b>{esc(draft.get('location', 'آلمان'))}</b>",
        f"پروتکل: <b>{esc(draft.get('protocol', 'VLESS Reality'))}</b>",
    ]
    if draft.get("coupon") and discount:
        lines.append(f"کد تخفیف: <code>{esc(draft['coupon'])}</code> ({fa_int(draft.get('percent', 0))}٪) → −{fa_int(discount)} تومان")
    lines.append(f"\n💰 مبلغ قابل پرداخت: <b>{fa_int(total)} تومان</b>")
    return "\n".join(lines)


def coupon_prompt_kb():
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("بدون کد تخفیف ⏭", callback_data="skipcoupon")],
            [InlineKeyboardButton("❌ انصراف", callback_data="cancel")],
        ]
    )


def confirm_kb():
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ ثبت سفارش و دریافت کد پیگیری", callback_data="confirmdraft")],
            [InlineKeyboardButton("❌ انصراف", callback_data="cancel")],
        ]
    )


def order_confirmation_text(res):
    return (
        "✅ <b>سفارش شما ثبت شد!</b>\n\n"
        f"کد پیگیری: <code>{esc(res['tracking_code'])}</code>\n"
        f"پلن: <b>{esc(res['plan_name'])}</b>\n"
        f"{spec_line(res)}\n"
        f"💰 مبلغ قابل پرداخت: <b>{fa_int(res['price_toman'])} تومان</b>\n\n"
        "💳 <b>پرداخت کارت‌به‌کارت:</b>\n"
        f"شماره کارت: <code>{esc(res['card_number'])}</code>\n"
        f"به نام: <b>{esc(res['card_holder'])}</b>\n\n"
        "بعد از واریز، روی دکمه <b>💳 ارسال رسید کارت‌به‌کارت</b> بزن و عکس رسید (یا متن آن) را بفرست.\n"
        "پس از تایید مدیر، لینک اشتراک و لینک VLESS همین‌جا برایت ارسال می‌شود."
    )


def order_confirmation_kb(code):
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("💳 ارسال رسید کارت‌به‌کارت", callback_data=f"receipt:{code}")],
            [InlineKeyboardButton("📦 پیگیری اشتراک", callback_data="m:lookup")],
            [InlineKeyboardButton("🏠 منوی اصلی", callback_data="m:main")],
        ]
    )


def lookup_result_text(user, orders):
    lines = ["📦 <b>نتیجه پیگیری</b>"]
    if user:
        status_fa = {"active": "فعال ✅", "suspended": "معلق ⛔", "expired": "منقضی ⏳"}.get(user.get("status"), user.get("status", ""))
        lines.append(f"👤 کاربر: <b>{esc(user.get('contact', ''))}</b> • وضعیت حساب: {status_fa}")
        if user.get("status") == "suspended":
            lines.append("⚠️ حساب شما توسط مدیر معلق شده است.")
    now = utcnow()
    for idx, o in enumerate(orders[:5]):
        st = o.get("effective_status") or o.get("status")
        st_fa = {
            "approved": "فعال ✅",
            "pending": "در انتظار تایید ⏳",
            "rejected": "رد شده ❌",
            "expired": "منقضی شده ⏳",
        }.get(st, st)
        lines.append(
            f"\n— کد پیگیری: <code>{esc(o['tracking_code'])}</code> • وضعیت: <b>{st_fa}</b>\n"
            f"   پلن: {esc(o['plan_name'])} — {fa_int(o['days'])} روز، {fa_int(o['gb'])} گیگ\n"
            f"   مبلغ: {fa_int(o['price_toman'])} تومان • ثبت: {fa_date(o['created_at'])}"
        )
        if st == "approved":
            used = fa_dec(o.get("used_gb", 0))
            if o.get("expired"):
                lines.append("   ⏳ این اشتراک منقضی شده است.")
            else:
                lines.append(
                    f"   📶 حجم باقی‌مانده: <b>{fa_dec(o['remaining_gb'])}</b> از {fa_int(o['gb'])} گیگ (مصرف‌شده: {used} گیگ)\n"
                    f"   📅 روز باقی‌مانده: <b>{fa_int(o['remaining_days'])}</b> از {fa_int(o['days'])} روز • انقضا: {fa_date(o['expires_at'])}"
                )
            if o.get("sub_link"):
                lines.append(f"   🔗 لینک اشتراک (Sub):\n   <code>{esc(o['sub_link'])}</code>")
            if o.get("vless_link"):
                lines.append(f"   🔗 لینک VLESS:\n   <code>{esc(o['vless_link'])}</code>")
        elif st == "pending":
            lines.append("   💳 برای فعال‌سازی، رسید پرداخت را از دکمه «ارسال رسید کارت‌به‌کارت» بفرست.")
        elif st == "rejected":
            lines.append("   ❌ این سفارش رد شده است. برای پیگیری با پشتیبانی تماس بگیر.")
    if len(orders) > 5:
        lines.append(f"\n<i>و {fa_int(len(orders) - 5)} سفارش دیگر…</i>")
    return "\n".join(lines)


def admin_stats_text():
    conn = connect()
    try:
        st = admin_stats(conn)
    finally:
        conn.close()
    return (
        "📊 <b>آمار فروش VPN بروتال</b>\n\n"
        f"💰 درآمد تاییدشده: <b>{fa_int(st['revenue_total'])} تومان</b>\n"
        f"⏳ در انتظار تایید: <b>{fa_int(st['revenue_pending'])} تومان</b>\n"
        f"🧾 سفارش‌ها: {fa_int(st['orders_total'])} کل • {fa_int(st['orders_pending'])} در انتظار • "
        f"{fa_int(st['orders_approved'])} تاییدشده • {fa_int(st['orders_rejected'])} ردشده\n"
        f"🟢 اشتراک‌های فعال: {fa_int(st['active_subscriptions'])}\n"
        f"👥 کاربران: {fa_int(st['users_total'])}\n"
        f"📈 ترافیک فروخته‌شده: {fa_int(st['traffic_sold_gb'])} گیگابایت\n"
        f"🌐 کانال‌ها: وب‌سایت {fa_int(st['web_orders'])} سفارش • ربات تلگرام {fa_int(st['telegram_orders'])} سفارش"
    )


def admin_order_caption(order, user, now=None):
    now = now or utcnow()
    order = order if isinstance(order, dict) else dict(order)
    u = dict(user) if user else {}
    lines = [
        "🧾 <b>رسید پرداخت جدید</b>",
        f"کد پیگیری: <code>{esc(order['tracking_code'])}</code>",
        f"مشتری: {esc(order['user_contact'])}" + (f" (TG ID: <code>{esc(u.get('telegram_id'))}</code>)" if u.get("telegram_id") else ""),
        f"پلن: <b>{esc(order['plan_name'])}</b>",
        f"مشخصات: {spec_line(order)}",
        f"مبلغ: <b>{fa_int(order['price_toman'])} تومان</b>"
        + (f" • کد تخفیف: <code>{esc(order['coupon_code'])}</code>" if order.get("coupon_code") else ""),
        f"کانال: {'ربات تلگرام' if order['source'] == 'telegram' else 'وب‌سایت'} • ثبت: {fa_datetime(order['created_at'])}",
    ]
    return "\n".join(lines)


def admin_decision_kb(order_id):
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ تایید و صدور اشتراک", callback_data=f"adm:ok:{int(order_id)}"),
                InlineKeyboardButton("❌ رد", callback_data=f"adm:no:{int(order_id)}"),
            ]
        ]
    )


# --------------------------------------------------------------------------
# Telegram helpers
# --------------------------------------------------------------------------


async def edit_or_reply(source, text, reply_markup=None):
    """Edit a callback message in place, or reply to a message. HTML parse mode."""
    if hasattr(source, "edit_message_text"):
        try:
            await source.edit_message_text(
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
            return
        except Exception as exc:  # message may be a photo/caption or identical
            logger.debug("edit_message_text failed, replying instead: %s", exc)
        msg = getattr(source, "message", None)
        if msg is not None:
            try:
                await msg.reply_text(
                    text=text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=reply_markup,
                    disable_web_page_preview=True,
                )
                return
            except Exception as exc:
                logger.warning("reply_text failed: %s", exc)
                return
        return
    if hasattr(source, "reply_text"):
        await source.reply_text(
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )


def clear_flow(context):
    context.user_data.pop("awaiting", None)
    context.user_data.pop("draft", None)


def get_awaiting(context):
    a = context.user_data.get("awaiting")
    return a if isinstance(a, dict) else {}


def set_awaiting(context, type_, **meta):
    a = {"type": type_}
    a.update(meta)
    context.user_data["awaiting"] = a


# --------------------------------------------------------------------------
# Custom-plan / checkout prompts
# --------------------------------------------------------------------------


async def start_custom(source, context):
    context.user_data["draft"] = {
        "plan_id": None,
        "plan_name": "پلن سفارشی",
        "days": None,
        "gb": None,
        "devices": 1,
        "location": "آلمان",
        "protocol": "VLESS Reality",
        "subtotal": 0,
        "coupon": "",
        "percent": 0,
    }
    set_awaiting(context, "days")
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("۳۰ روز", callback_data="cdays:30"),
                InlineKeyboardButton("۶۰ روز", callback_data="cdays:60"),
                InlineKeyboardButton("۹۰ روز", callback_data="cdays:90"),
            ],
            [
                InlineKeyboardButton("۱۸۰ روز", callback_data="cdays:180"),
                InlineKeyboardButton("۳۶۵ روز", callback_data="cdays:365"),
            ],
            [InlineKeyboardButton("❌ انصراف", callback_data="cancel")],
        ]
    )
    text = (
        "⚙️ <b>ساخت پلن سفارشی</b>\n\n"
        "⏱ <b>مرحله ۱ از ۵ — مدت زمان</b>\n"
        f"مدت اشتراک را انتخاب کن یا عدد دلخواه بین {fa_int(MIN_DAYS)} تا {fa_int(MAX_DAYS)} روز بفرست:"
    )
    await edit_or_reply(source, text, kb)


async def prompt_gb(source, context):
    set_awaiting(context, "gb")
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("۳۰ گیگ", callback_data="cgb:30"),
                InlineKeyboardButton("۵۰ گیگ", callback_data="cgb:50"),
                InlineKeyboardButton("۱۰۰ گیگ", callback_data="cgb:100"),
            ],
            [
                InlineKeyboardButton("۲۰۰ گیگ", callback_data="cgb:200"),
                InlineKeyboardButton("۵۰۰ گیگ", callback_data="cgb:500"),
            ],
            [InlineKeyboardButton("❌ انصراف", callback_data="cancel")],
        ]
    )
    text = (
        "📶 <b>مرحله ۲ از ۵ — حجم مصرفی</b>\n"
        f"حجم را انتخاب کن یا عدد دلخواه بین {fa_int(MIN_GB)} تا {fa_int(MAX_GB)} گیگابایت بفرست:"
    )
    await edit_or_reply(source, text, kb)


async def prompt_devices(source, context):
    set_awaiting(context, "devices")
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(f"{fa_int(i)} دستگاه", callback_data=f"cdev:{i}") for i in range(1, 4)],
            [InlineKeyboardButton(f"{fa_int(i)} دستگاه", callback_data=f"cdev:{i}") for i in range(4, 6)],
            [InlineKeyboardButton("❌ انصراف", callback_data="cancel")],
        ]
    )
    text = (
        "👥 <b>مرحله ۳ از ۵ — تعداد کاربر همزمان</b>\n"
        f"چند کاربر می‌توانند همزمان وصل شوند؟ (عدد {fa_int(MIN_DEVICES)} تا {fa_int(MAX_DEVICES)} را بفرست یا انتخاب کن)"
    )
    await edit_or_reply(source, text, kb)


async def prompt_location(source, context):
    set_awaiting(context, "location")
    rows = []
    row = []
    for idx, loc in enumerate(LOCATIONS):
        row.append(InlineKeyboardButton(loc, callback_data=f"cloc:{idx}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("❌ انصراف", callback_data="cancel")])
    text = "🌍 <b>مرحله ۴ از ۵ — لوکیشن سرور</b>\nکدام کشور را می‌خواهی؟"
    await edit_or_reply(source, text, InlineKeyboardMarkup(rows))


async def prompt_protocol(source, context):
    set_awaiting(context, "protocol")
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("VLESS Reality — پیشنهادی ✅", callback_data="cproto:0")],
            [InlineKeyboardButton("VMess — سازگاری بیشتر", callback_data="cproto:1")],
            [InlineKeyboardButton("❌ انصراف", callback_data="cancel")],
        ]
    )
    text = "🔐 <b>مرحله ۵ از ۵ — پروتکل اتصال</b>\nپروتکل را انتخاب کن:"
    await edit_or_reply(source, text, kb)


async def prompt_coupon(source, context):
    set_awaiting(context, "coupon")
    text = (
        "🎟 <b>کد تخفیف</b>\n"
        "اگر کد تخفیف داری همین‌جا بفرست؛ وگرنه روی دکمه «بدون کد تخفیف» بزن."
    )
    await edit_or_reply(source, text, coupon_prompt_kb())


async def show_confirm(source, context):
    draft = context.user_data.get("draft")
    if not draft:
        await edit_or_reply(source, "این درخواست منقضی شده است. از منو دوباره شروع کن.", main_menu_kb())
        return
    context.user_data.pop("awaiting", None)
    text = draft_summary_text(draft) + "\n\nبرای ثبت نهایی سفارش تایید کن:"
    await edit_or_reply(source, text, confirm_kb())


# --------------------------------------------------------------------------
# Receipt handling
# --------------------------------------------------------------------------


async def ask_for_receipt(source, context, code):
    conn = connect()
    try:
        row = get_order_by_code(conn, code)
        settings = get_settings(conn)
    finally:
        conn.close()
    if not row:
        await edit_or_reply(source, "سفارشی با این کد پیگیری پیدا نشد. کد را بررسی کن و دوباره بفرست.", cancel_kb())
        return False
    if row["status"] == "approved":
        await edit_or_reply(source, f"✅ سفارش <code>{esc(row['tracking_code'])}</code> قبلاً تایید شده است. برای دیدن لینک‌ها از «📦 پیگیری اشتراک» استفاده کن.", back_kb())
        return False
    if row["status"] == "rejected":
        await edit_or_reply(source, f"❌ سفارش <code>{esc(row['tracking_code'])}</code> رد شده است. برای سفارش جدید از منو اقدام کن.", back_kb())
        return False
    set_awaiting(context, "receipt", code=row["tracking_code"])
    text = (
        f"🧾 <b>ارسال رسید برای سفارش <code>{esc(row['tracking_code'])}</code></b>\n\n"
        f"پلن: <b>{esc(row['plan_name'])}</b>\n"
        f"مبلغ قابل پرداخت: <b>{fa_int(row['price_toman'])} تومان</b>\n\n"
        "💳 مبلغ را به کارت زیر واریز کن:\n"
        f"<code>{esc(settings.get('card_number', ''))}</code>\n"
        f"به نام: <b>{esc(settings.get('card_holder', ''))}</b>\n\n"
        "حالا <b>عکس رسید</b> (یا متن رسید / کد رهگیری) را همین‌جا بفرست تا برای مدیر ارسال شود."
    )
    await edit_or_reply(source, text, cancel_kb())
    return True


async def forward_receipt_to_admins(update, context, file_kind, note_text=None):
    """Forward a receipt (photo / document / text) to admin IDs with approve/reject buttons."""
    msg = update.message
    awaiting = get_awaiting(context)
    code = awaiting.get("code", "")
    if not code:
        await msg.reply_text("اول سفارش را انتخاب کن یا کد پیگیری را بفرست.", reply_markup=main_menu_kb())
        return

    conn = connect()
    try:
        row = get_order_by_code(conn, code)
        user = get_user_for_order(conn, row) if row else None
    finally:
        conn.close()

    if not row:
        await msg.reply_text("سفارشی با این کد پیگیری پیدا نشد.", reply_markup=main_menu_kb())
        context.user_data.pop("awaiting", None)
        return
    if row["status"] != "pending":
        status_fa = "تایید شده" if row["status"] == "approved" else "رد شده"
        await msg.reply_text(f"وضعیت این سفارش «{status_fa}» است و رسید جدیدی لازم ندارد.", reply_markup=main_menu_kb())
        context.user_data.pop("awaiting", None)
        return

    a_ids = admin_ids()
    if not a_ids:
        await msg.reply_text(
            "⚠️ آیدی مدیر هنوز تنظیم نشده است. مدیر باید آیدی عددی خود را با /id ببیند و در متغیر "
            "ADMIN_TELEGRAM_ID یا تنظیمات پنل وارد کند.",
            reply_markup=main_menu_kb(),
        )
        return

    row = dict(row)
    user = dict(user) if user else None
    caption = admin_order_caption(row, user)
    if note_text:
        caption += "\n\n📝 <b>رسید (متن کاربر):</b>\n" + esc(note_text[:1500])
    caption += f"\n\n👤 فرستنده: {esc(msg.from_user.full_name or '')} — <code>{esc(msg.from_user.id)}</code>"
    kb = admin_decision_kb(row["id"])

    delivered = 0
    for aid in a_ids:
        try:
            chat_id = int(aid)
            if file_kind == "photo":
                await context.bot.send_photo(
                    chat_id=chat_id, photo=msg.photo[-1].file_id, caption=caption,
                    parse_mode=ParseMode.HTML, reply_markup=kb,
                )
            elif file_kind == "document":
                await context.bot.send_document(
                    chat_id=chat_id, document=msg.document.file_id, caption=caption,
                    parse_mode=ParseMode.HTML, reply_markup=kb,
                )
            else:
                await context.bot.send_message(
                    chat_id=chat_id, text=caption, parse_mode=ParseMode.HTML, reply_markup=kb,
                    disable_web_page_preview=True,
                )
            delivered += 1
        except Exception as exc:
            logger.warning("Failed to forward receipt to admin %s: %s", aid, exc)

    context.user_data.pop("awaiting", None)
    if delivered:
        await msg.reply_text(
            f"✅ رسید سفارش <code>{esc(row['tracking_code'])}</code> برای مدیر ارسال شد.\n"
            "به‌محض تایید، لینک اشتراک و لینک VLESS همین‌جا برایت ارسال می‌شود.",
            parse_mode=ParseMode.HTML,
            reply_markup=main_menu_kb(),
        )
    else:
        await msg.reply_text(
            "⚠️ ارسال رسید به مدیر ناموفق بود. لطفاً کمی بعد دوباره تلاش کن یا با پشتیبانی تماس بگیر.",
            reply_markup=main_menu_kb(),
        )


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_flow(context)
    args = list(context.args or [])
    if args and str(args[0]).lower().startswith("pay_"):
        code = str(args[0])[4:].strip()
        sent = await ask_for_receipt(update.message, context, code)
        if sent:
            return
    await update.message.reply_text(main_text(), parse_mode=ParseMode.HTML, reply_markup=main_menu_kb(), disable_web_page_preview=True)


async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_flow(context)
    await update.message.reply_text(main_text(), parse_mode=ParseMode.HTML, reply_markup=main_menu_kb(), disable_web_page_preview=True)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(help_text(), parse_mode=ParseMode.HTML, reply_markup=main_menu_kb(), disable_web_page_preview=True)


async def cmd_app(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send the Mini App button (or explain how to configure WEBAPP_URL)."""
    if not webapp_enabled():
        await update.message.reply_text(
            "⚠️ آدرس مینی‌اپ هنوز تنظیم نشده است.\n"
            "مدیر باید متغیر محیطی <code>WEBAPP_URL</code> را برابر آدرس HTTPS مینی‌اپ بگذارد "
            "(مثلاً <code>https://vpn.example.com</code>) و ربات را دوباره اجرا کند.",
            parse_mode=ParseMode.HTML,
            reply_markup=main_menu_kb(),
            disable_web_page_preview=True,
        )
        return
    kb = InlineKeyboardMarkup(
        [
            [webapp_button()],
            [InlineKeyboardButton("📦 پیگیری اشتراک", callback_data="m:lookup")],
            [InlineKeyboardButton("🏠 منوی اصلی", callback_data="m:main")],
        ]
    )
    await update.message.reply_text(
        "🚀 <b>مینی‌اپ فروشگاه VPN بروتال</b>\n\n"
        "برای خرید پلن آماده یا سفارشی، دیدن «اشتراک من» و پنل ادمین روی دکمه زیر بزن:",
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
        disable_web_page_preview=True,
    )


async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    await update.message.reply_text(
        "🔑 <b>شناسه‌های شما</b>\n"
        f"آیدی عددی تلگرام: <code>{u.id}</code>\n"
        f"آیدی چت: <code>{update.effective_chat.id}</code>\n\n"
        "مدیر ربات باید این عدد را در متغیر محیطی <code>ADMIN_TELEGRAM_ID</code> "
        "یا فیلد «آیدی عددی تلگرام مدیر» در تنظیمات پنل وارد کند.",
        parse_mode=ParseMode.HTML,
    )


async def cmd_lookup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = list(context.args or [])
    if args:
        query = " ".join(args).strip()
        await send_lookup_reply(update.message, query)
        return
    set_awaiting(context, "lookup")
    await update.message.reply_text(
        "📦 <b>پیگیری اشتراک</b>\nکد پیگیری (مثل <code>VPN-9XK4M2</code>) یا آیدی تلگرام (@username) یا شماره موبایل را بفرست:",
        parse_mode=ParseMode.HTML, reply_markup=back_kb(),
    )


async def send_lookup_reply(message, query):
    conn = connect()
    try:
        res = lookup(conn, query)
    finally:
        conn.close()
    if not res:
        await message.reply_text(
            "اشتراکی با این کد پیگیری یا آیدی پیدا نشد.\nمثال: <code>VPN-9XK4M2</code> یا <code>@username</code>",
            parse_mode=ParseMode.HTML, reply_markup=back_kb(),
        )
        return
    user, orders = res
    await message.reply_text(
        lookup_result_text(user, orders),
        parse_mode=ParseMode.HTML, reply_markup=back_kb(), disable_web_page_preview=True,
    )


async def cmd_receipt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_receipt_menu(update.message, context, update.effective_user)


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text(
            f"⛔ این بخش ویژه مدیر است.\nآیدی عددی شما: <code>{update.effective_user.id}</code>",
            parse_mode=ParseMode.HTML,
        )
        return
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("⏳ سفارش‌های در انتظار", callback_data="pending_list")],
            [InlineKeyboardButton("🏠 منوی اصلی", callback_data="m:main")],
        ]
    )
    await update.message.reply_text(admin_stats_text(), parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)


async def cmd_pending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ این بخش ویژه مدیر است.")
        return
    await send_pending_list(context.bot, update.effective_chat.id)


async def send_pending_list(bot, chat_id):
    conn = connect()
    try:
        orders = pending_orders(conn)
        rows = []
        for o in orders:
            rows.append(o)
            u = get_user_for_order(conn, get_order_by_id(conn, o["id"]))
            caption = admin_order_caption(o, u)
            await bot.send_message(
                chat_id=chat_id, text=caption, parse_mode=ParseMode.HTML,
                reply_markup=admin_decision_kb(o["id"]), disable_web_page_preview=True,
            )
    finally:
        conn.close()
    if not orders:
        await bot.send_message(chat_id=chat_id, text="✅ هیچ سفارش در انتظاری نیست.")
    else:
        await bot.send_message(
            chat_id=chat_id,
            text=f"⏳ {fa_int(len(orders))} سفارش در انتظار تایید — برای مدیریت، پیام‌های بالا را بررسی کن یا پنل مدیریت مینی‌اپ را باز کن.",
        )


async def show_receipt_menu(source, context, tg_user):
    conn = connect()
    try:
        u = conn.execute("SELECT * FROM users WHERE telegram_id=?", (str(tg_user.id),)).fetchone()
        if not u and getattr(tg_user, "username", None):
            u = conn.execute(
                "SELECT * FROM users WHERE LOWER(contact)=LOWER(?)", ("@" + tg_user.username.lower(),)
            ).fetchone()
        orders = []
        if u:
            orders = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM orders WHERE user_id=? AND status='pending' ORDER BY id DESC",
                    (u["id"],),
                )
            ]
    finally:
        conn.close()

    set_awaiting(context, "receipt_code")
    if orders:
        rows = [
            [InlineKeyboardButton(
                f"🧾 {o['tracking_code']} — {o['plan_name']} — {fa_int(o['price_toman'])} تومان",
                callback_data=f"receipt:{o['tracking_code']}",
            )] for o in orders[:6]
        ]
        rows.append([InlineKeyboardButton("🏠 منوی اصلی", callback_data="m:main")])
        text = (
            "💳 <b>ارسال رسید کارت‌به‌کارت</b>\n\n"
            "کدام سفارش را می‌خواهی رسیدش را بفرستی؟ روی دکمه سفارش بزن، "
            "یا اگر کد پیگیری سفارش دیگری داری آن را همین‌جا بفرست:"
        )
        await edit_or_reply(source, text, InlineKeyboardMarkup(rows))
    else:
        text = (
            "💳 <b>ارسال رسید کارت‌به‌کارت</b>\n\n"
            "کد پیگیری سفارش را که بعد از خرید گرفتی همین‌جا بفرست تا رسید را برای مدیر ارسال کنی.\n"
            "مثال: <code>VPN-9XK4M2</code>"
        )
        await edit_or_reply(source, text, back_kb())


# --------------------------------------------------------------------------
# Callback query handler
# --------------------------------------------------------------------------


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not q:
        return
    try:
        await q.answer()
    except Exception:
        pass
    data = q.data or ""
    tg_user = q.from_user

    try:
        if data == "m:main":
            clear_flow(context)
            await edit_or_reply(q, main_text(), main_menu_kb())
            return
        if data == "m:plans":
            conn = connect()
            try:
                text, kb = plans_list_view(conn)
            finally:
                conn.close()
            await edit_or_reply(q, text, kb)
            return
        if data == "m:custom" or data == "custom:start":
            await start_custom(q, context)
            return
        if data == "m:lookup":
            set_awaiting(context, "lookup")
            await edit_or_reply(
                q,
                "📦 <b>پیگیری اشتراک</b>\nکد پیگیری (مثل <code>VPN-9XK4M2</code>) یا آیدی تلگرام (@username) یا شماره موبایل را بفرست:",
                back_kb(),
            )
            return
        if data == "m:receipt":
            await show_receipt_menu(q, context, tg_user)
            return
        if data == "m:help":
            await edit_or_reply(q, help_text(), back_kb())
            return
        if data == "m:admin" or data == "admin_menu":
            if not is_admin(tg_user.id):
                await edit_or_reply(q, "⛔ این بخش ویژه مدیر است.", main_menu_kb())
                return
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("⏳ سفارش‌های در انتظار", callback_data="pending_list")],
                    [InlineKeyboardButton("🏠 منوی اصلی", callback_data="m:main")],
                ]
            )
            await edit_or_reply(q, admin_stats_text(), kb)
            return
        if data == "pending_list":
            if not is_admin(tg_user.id):
                await edit_or_reply(q, "⛔ این بخش ویژه مدیر است.", main_menu_kb())
                return
            await send_pending_list(context.bot, q.message.chat_id)
            return
        if data == "cancel":
            clear_flow(context)
            await edit_or_reply(q, "لغو شد. از منوی زیر انتخاب کن:", main_menu_kb())
            return
        if data.startswith("plan:"):
            plan_id = parse_int(data.split(":", 1)[1], 1)
            conn = connect()
            try:
                text, kb = plan_detail_view(conn, plan_id)
            finally:
                conn.close()
            await edit_or_reply(q, text, kb)
            return
        if data.startswith("buyplan:"):
            plan_id = parse_int(data.split(":", 1)[1], 1)
            conn = connect()
            try:
                p = get_plan(conn, plan_id)
            finally:
                conn.close()
            if not p:
                await edit_or_reply(q, "این پلن پیدا نشد یا غیرفعال شده است.", back_kb())
                return
            context.user_data["draft"] = {
                "plan_id": int(p["id"]),
                "plan_name": p["name"],
                "days": int(p["days"]),
                "gb": int(p["gb"]),
                "devices": int(p["devices"]),
                "location": p["location"],
                "protocol": p["protocol"],
                "subtotal": int(p["price_toman"]),
                "coupon": "",
                "percent": 0,
            }
            await prompt_coupon(q, context)
            return
        if data == "skipcoupon":
            draft = context.user_data.get("draft")
            if not draft:
                await edit_or_reply(q, "این درخواست منقضی شده است. از منو دوباره شروع کن.", main_menu_kb())
                return
            draft["coupon"] = ""
            draft["percent"] = 0
            await show_confirm(q, context)
            return
        if data.startswith("cdays:"):
            draft = context.user_data.get("draft")
            if not draft:
                await edit_or_reply(q, "این درخواست منقضی شده است. از منو دوباره شروع کن.", main_menu_kb())
                return
            v = parse_int(data.split(":", 1)[1], MIN_DAYS, MAX_DAYS)
            if v is None:
                await prompt_days_again(q, context)
                return
            draft["days"] = v
            await prompt_gb(q, context)
            return
        if data.startswith("cgb:"):
            draft = context.user_data.get("draft")
            if not draft:
                await edit_or_reply(q, "این درخواست منقضی شده است. از منو دوباره شروع کن.", main_menu_kb())
                return
            v = parse_int(data.split(":", 1)[1], MIN_GB, MAX_GB)
            if v is None:
                await prompt_gb(q, context)
                return
            draft["gb"] = v
            await prompt_devices(q, context)
            return
        if data.startswith("cdev:"):
            draft = context.user_data.get("draft")
            if not draft:
                await edit_or_reply(q, "این درخواست منقضی شده است. از منو دوباره شروع کن.", main_menu_kb())
                return
            v = parse_int(data.split(":", 1)[1], MIN_DEVICES, MAX_DEVICES)
            if v is None:
                await prompt_devices(q, context)
                return
            draft["devices"] = v
            await prompt_location(q, context)
            return
        if data.startswith("cloc:"):
            draft = context.user_data.get("draft")
            if not draft:
                await edit_or_reply(q, "این درخواست منقضی شده است. از منو دوباره شروع کن.", main_menu_kb())
                return
            idx = parse_int(data.split(":", 1)[1], 0, len(LOCATIONS) - 1)
            if idx is None:
                await prompt_location(q, context)
                return
            draft["location"] = LOCATIONS[idx]
            await prompt_protocol(q, context)
            return
        if data.startswith("cproto:"):
            draft = context.user_data.get("draft")
            if not draft:
                await edit_or_reply(q, "این درخواست منقضی شده است. از منو دوباره شروع کن.", main_menu_kb())
                return
            idx = parse_int(data.split(":", 1)[1], 0, len(PROTOCOLS) - 1)
            if idx is None:
                await prompt_protocol(q, context)
                return
            draft["protocol"] = PROTOCOLS[idx]
            conn = connect()
            try:
                settings = get_settings(conn)
            finally:
                conn.close()
            draft["subtotal"] = custom_subtotal(draft["days"], draft["gb"], draft["devices"], settings)
            draft["plan_id"] = None
            draft["plan_name"] = "پلن سفارشی"
            await prompt_coupon(q, context)
            return
        if data == "confirmdraft":
            draft = context.user_data.get("draft")
            if not draft:
                await edit_or_reply(q, "این درخواست منقضی شده است. از منو دوباره شروع کن.", main_menu_kb())
                return
            if not draft.get("days") or not draft.get("gb") or not draft.get("subtotal"):
                await edit_or_reply(q, "مشخصات پلن کامل نیست. دوباره از منو شروع کن.", main_menu_kb())
                return
            conn = connect()
            try:
                res = create_order_from_draft(conn, draft, tg_user)
            finally:
                conn.close()
            if "error" in res:
                await edit_or_reply(q, "⚠️ " + esc(res["error"]), main_menu_kb())
                return
            clear_flow(context)
            await edit_or_reply(q, order_confirmation_text(res), order_confirmation_kb(res["tracking_code"]))
            return
        if data.startswith("receipt:"):
            code = data.split(":", 1)[1].strip()
            await ask_for_receipt(q, context, code)
            return
        if data.startswith("adm:"):
            await handle_admin_decision(q, context, data)
            return
    except Exception as exc:  # keep the bot alive on unexpected errors
        logger.exception("Error in callback handler (%s): %s", data, exc)
        try:
            await q.message.reply_text("⚠️ خطای غیرمنتظره رخ داد. لطفاً دوباره تلاش کن.", reply_markup=main_menu_kb())
        except Exception:
            pass


async def prompt_days_again(source, context):
    set_awaiting(context, "days")
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("۳۰ روز", callback_data="cdays:30"),
                InlineKeyboardButton("۶۰ روز", callback_data="cdays:60"),
                InlineKeyboardButton("۹۰ روز", callback_data="cdays:90"),
            ],
            [InlineKeyboardButton("❌ انصراف", callback_data="cancel")],
        ]
    )
    await edit_or_reply(
        source,
        f"⏱ مدت زمان را انتخاب کن یا عددی بین {fa_int(MIN_DAYS)} تا {fa_int(MAX_DAYS)} روز بفرست:",
        kb,
    )


async def notify_customer(context, order):
    """Send the issued subscription (or rejection) to the customer's Telegram chat."""
    tg_id = ""
    if order.get("user_id"):
        conn = connect()
        try:
            u = conn.execute("SELECT telegram_id FROM users WHERE id=?", (order["user_id"],)).fetchone()
            if u and u["telegram_id"]:
                tg_id = str(u["telegram_id"]).strip()
        finally:
            conn.close()
    if not tg_id or not tg_id.isdigit():
        return "⚠️ این سفارش آیدی عددی تلگرام ندارد؛ لینک را دستی برای کاربر بفرست."

    d = full_order_dict(order)
    if d["status"] == "approved":
        text = (
            "✅ <b>پرداخت شما تایید شد و اشتراک فعال شد!</b>\n\n"
            f"کد پیگیری: <code>{esc(d['tracking_code'])}</code>\n"
            f"پلن: <b>{esc(d['plan_name'])}</b>\n"
            f"{spec_line(d)}\n"
            f"📅 تاریخ انقضا: <b>{fa_date(d['expires_at'])}</b>\n\n"
            f"🔗 <b>لینک اشتراک (Sub):</b>\n<code>{esc(d['sub_link'])}</code>\n\n"
            f"🔗 <b>لینک VLESS:</b>\n<code>{esc(d['vless_link'])}</code>\n\n"
            "لینک را در Hiddify / v2rayNG / Streisand وارد کن."
        )
    else:
        text = (
            "❌ <b>سفارش شما رد شد.</b>\n\n"
            f"کد پیگیری: <code>{esc(d['tracking_code'])}</code>\n"
            "اگر مبلغی پرداخت کرده‌ای، رسید و کد پیگیری را برای پشتیبانی بفرست تا بررسی شود."
        )
    try:
        await context.bot.send_message(chat_id=int(tg_id), text=text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        return "📨 پیام و لینک‌ها برای کاربر در تلگرام ارسال شد."
    except Exception as exc:
        logger.warning("Could not notify customer %s: %s", tg_id, exc)
        return "⚠️ ارسال پیام به کاربر ناموفق بود (شاید ربات را بلاک کرده است)."


async def finalize_admin_message(q, suffix):
    msg = q.message
    if msg is None:
        return
    if getattr(msg, "caption", None) is not None:
        try:
            await msg.edit_caption(
                caption=(msg.caption or "") + "\n\n" + suffix,
                parse_mode=ParseMode.HTML,
                reply_markup=None,
            )
            return
        except Exception as exc:
            logger.debug("edit_caption failed: %s", exc)
    try:
        await msg.edit_text(
            text=(msg.text or "") + "\n\n" + suffix,
            parse_mode=ParseMode.HTML,
            reply_markup=None,
            disable_web_page_preview=True,
        )
    except Exception as exc:
        logger.debug("edit_text failed: %s", exc)


async def handle_admin_decision(q, context, data):
    if not is_admin(q.from_user.id):
        try:
            await q.message.reply_text("⛔ شما مدیر این ربات نیستید.")
        except Exception:
            pass
        return
    parts = data.split(":")
    if len(parts) < 3:
        return
    decision = parts[1]
    order_id = parse_int(parts[2], 1)
    if order_id is None:
        return

    if decision == "ok":
        order, outcome = approve_order(order_id)
        if outcome == "not_found":
            await finalize_admin_message(q, "⚠️ این سفارش دیگر وجود ندارد.")
            return
        if outcome == "already_approved":
            await finalize_admin_message(q, "ℹ️ این سفارش از قبل تایید شده بود.")
            return
        suffix = "✅ <b>تایید شد — اشتراک صادر و فعال شد.</b>"
        notify = await notify_customer(context, order)
        suffix += "\n" + notify
        await finalize_admin_message(q, suffix)
        return

    if decision == "no":
        order, outcome = reject_order(order_id)
        if outcome == "not_found":
            await finalize_admin_message(q, "⚠️ این سفارش دیگر وجود ندارد.")
            return
        if outcome == "cannot_reject_approved":
            await finalize_admin_message(q, "⚠️ سفارش تاییدشده قابل رد کردن نیست.")
            return
        if outcome == "already_rejected":
            await finalize_admin_message(q, "ℹ️ این سفارش از قبل رد شده بود.")
            return
        suffix = "❌ <b>رد شد.</b>"
        notify = await notify_customer(context, order)
        suffix += "\n" + notify
        await finalize_admin_message(q, suffix)
        return


# --------------------------------------------------------------------------
# Message handlers
# --------------------------------------------------------------------------


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.text:
        return
    text = msg.text.strip()
    tg_user = update.effective_user
    awaiting = get_awaiting(context)
    atype = awaiting.get("type")

    try:
        if atype == "days":
            v = parse_int(text, MIN_DAYS, MAX_DAYS)
            if v is None:
                await msg.reply_text(
                    f"⚠️ عدد معتبر بفرست: بین {fa_int(MIN_DAYS)} تا {fa_int(MAX_DAYS)} روز.",
                    reply_markup=back_kb(),
                )
                return
            draft = context.user_data.get("draft") or {}
            draft["days"] = v
            context.user_data["draft"] = draft
            await prompt_gb(msg, context)
            return

        if atype == "gb":
            v = parse_int(text, MIN_GB, MAX_GB)
            if v is None:
                await msg.reply_text(
                    f"⚠️ عدد معتبر بفرست: بین {fa_int(MIN_GB)} تا {fa_int(MAX_GB)} گیگابایت.",
                    reply_markup=back_kb(),
                )
                return
            draft = context.user_data.get("draft") or {}
            draft["gb"] = v
            context.user_data["draft"] = draft
            await prompt_devices(msg, context)
            return

        if atype == "devices":
            v = parse_int(text, MIN_DEVICES, MAX_DEVICES)
            if v is None:
                await msg.reply_text(
                    f"⚠️ تعداد کاربر همزمان باید بین {fa_int(MIN_DEVICES)} تا {fa_int(MAX_DEVICES)} باشد.",
                    reply_markup=back_kb(),
                )
                return
            draft = context.user_data.get("draft") or {}
            draft["devices"] = v
            context.user_data["draft"] = draft
            await prompt_location(msg, context)
            return

        if atype == "coupon":
            code = to_ascii_digits(text).strip().upper().replace(" ", "")
            draft = context.user_data.get("draft")
            if not draft:
                await msg.reply_text("این درخواست منقضی شده است. از منو دوباره شروع کن.", reply_markup=main_menu_kb())
                return
            conn = connect()
            try:
                crow = conn.execute(
                    "SELECT * FROM coupons WHERE UPPER(code)=? AND active=1", (code,)
                ).fetchone()
            finally:
                conn.close()
            if not crow:
                await msg.reply_text(
                    "⚠️ کد تخفیف وارد شده معتبر نیست. کد دیگری بفرست یا روی «بدون کد تخفیف» بزن.",
                    reply_markup=coupon_prompt_kb(),
                )
                return
            draft["coupon"] = crow["code"]
            draft["percent"] = int(crow["percent"])
            context.user_data["draft"] = draft
            await show_confirm(msg, context)
            return

        if atype == "lookup":
            context.user_data.pop("awaiting", None)
            await send_lookup_reply(msg, text)
            return

        if atype == "receipt_code":
            code = to_ascii_digits(text).strip().upper()
            context.user_data.pop("awaiting", None)
            if not re.fullmatch(r"[A-Z0-9\-_]{4,24}", code):
                await msg.reply_text("کد پیگیری معتبر نیست. مثال: <code>VPN-9XK4M2</code>", parse_mode=ParseMode.HTML, reply_markup=back_kb())
                return
            await ask_for_receipt(msg, context, code)
            return

        if atype == "receipt":
            await forward_receipt_to_admins(update, context, "text", note_text=text)
            return

        # Default: if it looks like a tracking code, show its status; otherwise show the menu.
        if re.fullmatch(r"VPN-[A-Z0-9]{4,10}", to_ascii_digits(text).strip().upper()):
            await send_lookup_reply(msg, text)
            return
        await msg.reply_text("از منوی زیر یک گزینه انتخاب کن:", reply_markup=main_menu_kb())
    except Exception as exc:
        logger.exception("Error in text handler: %s", exc)
        try:
            await msg.reply_text("⚠️ خطای غیرمنتظره رخ داد. لطفاً دوباره تلاش کن.", reply_markup=main_menu_kb())
        except Exception:
            pass


async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.photo:
        return
    awaiting = get_awaiting(context)
    if awaiting.get("type") != "receipt":
        await msg.reply_text(
            "برای ارسال رسید، اول از منوی «💳 ارسال رسید کارت‌به‌کارت» سفارش را انتخاب کن یا کد پیگیری را بفرست.",
            reply_markup=main_menu_kb(),
        )
        return
    try:
        await forward_receipt_to_admins(update, context, "photo")
    except Exception as exc:
        logger.exception("Error forwarding photo receipt: %s", exc)
        await msg.reply_text("⚠️ ارسال رسید ناموفق بود. دوباره تلاش کن.", reply_markup=main_menu_kb())


async def on_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.document:
        return
    awaiting = get_awaiting(context)
    if awaiting.get("type") != "receipt":
        await msg.reply_text(
            "برای ارسال رسید، اول از منوی «💳 ارسال رسید کارت‌به‌کارت» سفارش را انتخاب کن یا کد پیگیری را بفرست.",
            reply_markup=main_menu_kb(),
        )
        return
    try:
        await forward_receipt_to_admins(update, context, "document")
    except Exception as exc:
        logger.exception("Error forwarding document receipt: %s", exc)
        await msg.reply_text("⚠️ ارسال رسید ناموفق بود. دوباره تلاش کن.", reply_markup=main_menu_kb())


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error("Unhandled bot error: %s", context.error, exc_info=context.error)


# --------------------------------------------------------------------------
# Application bootstrap
# --------------------------------------------------------------------------


async def post_init(application: Application):
    commands = [
        BotCommand("start", "شروع و منوی اصلی"),
        BotCommand("menu", "نمایش منوی اصلی"),
    ]
    if webapp_enabled():
        commands.append(BotCommand("app", "باز کردن مینی‌اپ فروشگاه"))
    commands.extend(
        [
            BotCommand("lookup", "پیگیری اشتراک"),
            BotCommand("receipt", "ارسال رسید کارت‌به‌کارت"),
            BotCommand("id", "نمایش آیدی عددی تلگرام شما"),
            BotCommand("help", "راهنما"),
            BotCommand("admin", "آمار فروش (ویژه مدیر)"),
            BotCommand("pending", "سفارش‌های در انتظار (ویژه مدیر)"),
        ]
    )
    try:
        await application.bot.set_my_commands(commands)
    except Exception as exc:
        logger.debug("set_my_commands failed: %s", exc)

    if webapp_enabled():
        try:
            await application.bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="🛍 فروشگاه",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            )
            logger.info("Chat menu button set to Mini App: %s", WEBAPP_URL)
        except Exception as exc:
            logger.warning("set_chat_menu_button failed: %s", exc)
    else:
        logger.info("WEBAPP_URL is not set; the Mini App button is disabled (bot menu only).")


def build_application(token=None):
    token = (token or BOT_TOKEN).strip()
    if not token or ":" not in token:
        raise RuntimeError(
            "BOT_TOKEN تنظیم نشده است. توکن ربات را از @BotFather بگیر و در فایل .env یا متغیر محیطی BOT_TOKEN بگذار."
        )
    app = Application.builder().token(token).post_init(post_init).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("menu", cmd_menu))
    app.add_handler(CommandHandler("app", cmd_app))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("id", cmd_id))
    app.add_handler(CommandHandler("lookup", cmd_lookup))
    app.add_handler(CommandHandler("receipt", cmd_receipt))
    app.add_handler(CommandHandler("admin", cmd_admin))
    app.add_handler(CommandHandler("pending", cmd_pending))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)
    return app


def main():
    if not BOT_TOKEN:
        print("❌ BOT_TOKEN تنظیم نشده است.")
        print("   توکن ربات را از @BotFather بگیر و در فایل .env یا متغیر محیطی BOT_TOKEN قرار بده.")
        print("   نمونه: export BOT_TOKEN=\"123456:ABC-DEF...\"")
        raise SystemExit(1)
    init_db()
    ids = admin_ids()
    if not ids:
        logger.warning(
            "ADMIN_TELEGRAM_ID تنظیم نشده است؛ در تلگرام دستور /id را بفرست و آیدی عددی خود را در .env یا تنظیمات پنل بگذار."
        )
    else:
        logger.info("Admin Telegram IDs: %s", ", ".join(sorted(ids)))
    logger.info("Database: %s", DB_PATH)
    if webapp_enabled():
        logger.info("Mini App URL: %s", WEBAPP_URL)
    else:
        logger.info("WEBAPP_URL not set (Mini App button disabled; set an https:// URL to enable it).")
    app = build_application()
    logger.info("VPN BRUTAL bot is starting (polling)…")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
