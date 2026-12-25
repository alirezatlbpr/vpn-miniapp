"""VPN BRUTAL — Telegram Mini App backend (Flask + SQLite).

Serves the Neo-Brutalist Telegram Mini App (``webapp/index.html``) and the
JSON API used by it. The companion Telegram bot (``bot.py``) shares the same
SQLite schema (``vpn_panel.db``) so orders, users, coupons and settings are
visible from both the Mini App and the bot.

Telegram WebApp ``initData`` is verified with HMAC-SHA256 (see
``verify_telegram_init_data``); when the verified Telegram user id is a
configured admin (``ADMIN_TELEGRAM_ID`` env or the ``admin_telegram_id``
setting) the admin API is unlocked without a PIN.
"""

from __future__ import annotations

import os
import re
import json
import uuid
import math
import hmac
import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl

from flask import Flask, jsonify, request, send_from_directory

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:  # pragma: no cover - python-dotenv is optional at runtime
    pass

app = Flask(__name__)
app.json.ensure_ascii = False
app.json.sort_keys = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR") or BASE_DIR
DB_PATH = os.environ.get("VPN_DB_PATH", "").strip() or os.path.join(DATA_DIR, "vpn_panel.db")
WEBAPP_DIR = os.path.join(BASE_DIR, "webapp")

# Telegram Mini App configuration (kept in sync with bot.py)
BOT_TOKEN_ENV = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_TELEGRAM_ID_ENV = os.environ.get("ADMIN_TELEGRAM_ID", "").strip()
try:
    INIT_DATA_MAX_AGE = int(os.environ.get("INIT_DATA_MAX_AGE", "86400") or 86400)
except ValueError:
    INIT_DATA_MAX_AGE = 86400
# Set VPN_SEED_DEMO=0 on a real deployment to skip the demo users/orders.
SEED_DEMO = os.environ.get("VPN_SEED_DEMO", "1").strip().lower() not in ("0", "false", "no", "off")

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

DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
TG_USERNAME_RE = re.compile(r"^@[A-Za-z0-9_]{3,32}$")
TRACKING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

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


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


# --------------------------------------------------------------------------
# Small helpers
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


def parse_int(value, lo=None, hi=None, default=None):
    """Parse an int from Latin/Persian digits. Returns default when invalid."""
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


def normalize_contact(raw):
    """Canonical @username (lowercase) or phone digits. Returns None if invalid."""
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
    # Contact placeholder the Telegram bot uses for users without a @username.
    if re.fullmatch(r"tg_\d{1,20}", c):
        return c
    return None


def mask_contact(contact):
    c = str(contact or "")
    if c.startswith("@"):
        if len(c) >= 4:
            return c[:3] + "***" + c[-1]
        return "***"
    digits = c.lstrip("+")
    if len(digits) >= 7:
        return digits[:4] + "***" + digits[-3:]
    return "***"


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


def generate_tracking_code(conn):
    for _ in range(25):
        code = "VPN-" + "".join(secrets.choice(TRACKING_ALPHABET) for _ in range(6))
        if not conn.execute("SELECT 1 FROM orders WHERE tracking_code=?", (code,)).fetchone():
            return code
    return "VPN-" + uuid.uuid4().hex[:8].upper()


def provision_subscription(order_row, settings):
    """Generate subscription links for an approved order.

    When ``panel_api_url`` is configured and Marzban credentials are in the
    environment (MARZBAN_USERNAME / MARZBAN_PASSWORD), a best-effort attempt is
    made to create a real Marzban user. On any failure (or without credentials)
    deterministic placeholder VLESS / sub links are returned instead.
    """
    tracking = order_row["tracking_code"]
    location = order_row["location"]
    url = (settings.get("panel_api_url") or "").strip().rstrip("/")
    sub, vless = placeholder_links(tracking, location, url)
    m_user = os.environ.get("MARZBAN_USERNAME", "").strip()
    m_pass = os.environ.get("MARZBAN_PASSWORD", "").strip()
    if not (url.startswith("http") and m_user and m_pass):
        return sub, vless
    try:
        import requests  # imported lazily: only when a panel is configured

        tok = requests.post(
            f"{url}/api/admin/token",
            data={"username": m_user, "password": m_pass},
            timeout=4,
        )
        if tok.status_code != 200:
            return sub, vless
        token = tok.json().get("access_token")
        if not token:
            return sub, vless
        uname = "vpn_" + re.sub(r"[^A-Za-z0-9]", "", tracking).lower()
        expire_dt = parse_iso(order_row["expires_at"]) or (
            utcnow() + timedelta(days=int(order_row["days"] or 30))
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
            timeout=4,
        )
        if r.status_code in (200, 201):
            data = r.json()
            real_sub = data.get("subscription_url") or ""
            links = data.get("links") or []
            if real_sub:
                if real_sub.startswith("/"):
                    real_sub = url + real_sub
                return real_sub, (links[0] if links else vless)
    except Exception:
        pass
    return sub, vless


# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------

def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def transaction(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise


def get_db():
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except Exception:
        pass
    conn.executescript(SCHEMA_SQL)
    row = conn.execute("SELECT value FROM settings WHERE key='seeded'").fetchone()
    if not row or row["value"] != "1":
        try:
            with transaction(conn):
                row = conn.execute("SELECT value FROM settings WHERE key='seeded'").fetchone()
                if not row or row["value"] != "1":
                    seed_all(conn)
                    conn.execute(
                        "INSERT INTO settings(key,value) VALUES('seeded','1') "
                        "ON CONFLICT(key) DO UPDATE SET value='1'"
                    )
        except sqlite3.OperationalError:
            # Another request may hold the write lock while seeding; wait a bit.
            row = conn.execute("SELECT value FROM settings WHERE key='seeded'").fetchone()
            if not row or row["value"] != "1":
                raise
    return conn


def seed_all(conn):
    now = utcnow()
    for key, value in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, value))

    if conn.execute("SELECT COUNT(*) AS c FROM plans").fetchone()["c"] == 0:
        plans = [
            (
                "economic",
                "اقتصادی",
                "برای مرور وب، شبکه‌های اجتماعی و استفاده روزمره.",
                30,
                30,
                1,
                "آلمان",
                "VLESS Reality",
                59000,
                "پرفروش",
                "lime",
            ),
            (
                "gaming",
                "گیمینگ / پینگ پایین",
                "مسیر بهینه برای بازی آنلاین، بدون افت فریم و لگ.",
                30,
                75,
                2,
                "فینلاند",
                "VLESS Reality",
                149000,
                "پینگ ~18ms",
                "blue",
            ),
            (
                "pro",
                "نامحدود / حرفه‌ای",
                "برای مصرف سنگین، خانواده و دانلود حجم بالا.",
                90,
                300,
                5,
                "هلند",
                "VLESS Reality",
                549000,
                "بهترین ارزش",
                "yellow",
            ),
        ]
        for p in plans:
            conn.execute(
                "INSERT INTO plans(slug,name,tagline,days,gb,devices,location,protocol,price_toman,badge,accent,active) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,1)",
                p,
            )

    if conn.execute("SELECT COUNT(*) AS c FROM coupons").fetchone()["c"] == 0:
        conn.execute(
            "INSERT OR IGNORE INTO coupons(code,percent,active,created_at) VALUES(?,?,1,?)",
            ("WELCOME20", 20, iso(now - timedelta(days=20))),
        )
        conn.execute(
            "INSERT OR IGNORE INTO coupons(code,percent,active,created_at) VALUES(?,?,1,?)",
            ("YALDA15", 15, iso(now - timedelta(days=10))),
        )

    if not SEED_DEMO:
        return
    if conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] > 0:
        return
    if conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"] > 0:
        return

    # --- Sample users -------------------------------------------------------
    users = [
        ("@sara_mhm", "582910447", "", "@sara_mhm", "active", now - timedelta(days=12, hours=3)),
        ("@amir_rzi", "104392817", "", "@amir_rzi", "active", now - timedelta(days=8, hours=1)),
        ("", "", "09123456789", "09123456789", "active", now - timedelta(hours=2)),
        ("@hosein_ah", "774203196", "", "@hosein_ah", "active", now - timedelta(minutes=25)),
    ]
    user_ids = []
    for username, tg_id, phone, contact, status, created in users:
        cur = conn.execute(
            "INSERT INTO users(username,telegram_id,phone,contact,status,created_at) VALUES(?,?,?,?,?,?)",
            (username, tg_id, phone, contact, status, iso(created)),
        )
        user_ids.append(cur.lastrowid)

    plan_rows = {r["slug"]: r for r in conn.execute("SELECT * FROM plans")}

    # --- Sample orders (2 approved, 2 pending; web & telegram) -------------
    samples = [
        {
            "code": "VPN-9XK4M2",
            "source": "telegram",
            "user_id": user_ids[0],
            "contact": "@sara_mhm",
            "plan": plan_rows.get("pro"),
            "plan_name": "نامحدود / حرفه‌ای",
            "days": 90,
            "gb": 300,
            "devices": 5,
            "location": "هلند",
            "protocol": "VLESS Reality",
            "price": 549000,
            "coupon": "",
            "status": "approved",
            "created": now - timedelta(days=12, hours=2),
            "expires": now + timedelta(days=78, hours=-2),
            "used_gb": 87.5,
        },
        {
            "code": "VPN-3F7QW8",
            "source": "web",
            "user_id": user_ids[1],
            "contact": "@amir_rzi",
            "plan": plan_rows.get("gaming"),
            "plan_name": "گیمینگ / پینگ پایین",
            "days": 30,
            "gb": 75,
            "devices": 2,
            "location": "فینلاند",
            "protocol": "VLESS Reality",
            "price": 126650,
            "coupon": "YALDA15",
            "status": "approved",
            "created": now - timedelta(days=8),
            "expires": now + timedelta(days=22),
            "used_gb": 31.2,
        },
        {
            "code": "VPN-5HJ2NP",
            "source": "web",
            "user_id": user_ids[2],
            "contact": "09123456789",
            "plan": None,
            "plan_name": "پلن سفارشی",
            "days": 30,
            "gb": 50,
            "devices": 1,
            "location": "آلمان",
            "protocol": "VLESS Reality",
            "price": 82800,
            "coupon": "WELCOME20",
            "status": "pending",
            "created": now - timedelta(hours=2),
            "expires": None,
            "used_gb": 0,
        },
        {
            "code": "VPN-8RT6ZC",
            "source": "telegram",
            "user_id": user_ids[3],
            "contact": "@hosein_ah",
            "plan": plan_rows.get("economic"),
            "plan_name": "اقتصادی",
            "days": 30,
            "gb": 30,
            "devices": 1,
            "location": "آلمان",
            "protocol": "VLESS Reality",
            "price": 59000,
            "coupon": "",
            "status": "pending",
            "created": now - timedelta(minutes=25),
            "expires": None,
            "used_gb": 0,
        },
    ]
    for s in samples:
        sub, vless = placeholder_links(s["code"], s["location"], "")
        conn.execute(
            "INSERT INTO orders(tracking_code,source,user_id,user_contact,plan_id,plan_name,days,gb,devices,"
            "location,protocol,price_toman,coupon_code,status,sub_link,vless_link,created_at,expires_at,used_gb) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                s["code"],
                s["source"],
                s["user_id"],
                s["contact"],
                s["plan"]["id"] if s["plan"] is not None else None,
                s["plan_name"],
                s["days"],
                s["gb"],
                s["devices"],
                s["location"],
                s["protocol"],
                s["price"],
                s["coupon"],
                s["status"],
                sub,
                vless,
                iso(s["created"]),
                iso(s["expires"]) if s["expires"] else None,
                s["used_gb"],
            ),
        )


# --------------------------------------------------------------------------
# Telegram Mini App initData verification & identity
# --------------------------------------------------------------------------

def _bot_token(conn=None):
    """Bot token used to verify initData: BOT_TOKEN env wins, then the DB setting."""
    if BOT_TOKEN_ENV:
        return BOT_TOKEN_ENV
    if conn is not None:
        try:
            token = (get_settings(conn).get("bot_token") or "").strip()
            if token:
                return token
        except Exception:
            pass
    return (os.environ.get("BOT_TOKEN") or "").strip()


def verify_telegram_init_data(init_data, bot_token, max_age_seconds=INIT_DATA_MAX_AGE):
    """Validate ``Telegram.WebApp.initData`` using the WebAppData HMAC scheme.

    https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app

    Returns a dict with ``ok`` (bool), ``user`` (parsed dict or None),
    ``auth_date`` (unix ts), ``query_id``, ``start_param`` and ``error``.
    """
    result = {
        "ok": False,
        "user": None,
        "auth_date": None,
        "query_id": "",
        "start_param": "",
        "error": "",
    }
    if not init_data or not bot_token:
        result["error"] = "initData or bot token missing"
        return result
    try:
        pairs = parse_qsl(str(init_data), keep_blank_values=True, strict_parsing=False)
    except Exception:
        result["error"] = "malformed initData"
        return result
    received_hash = ""
    data = []
    for key, value in pairs:
        if key == "hash":
            received_hash = value
        else:
            data.append((key, value))
    if not received_hash:
        result["error"] = "missing hash"
        return result
    data.sort(key=lambda kv: kv[0])
    data_check_string = "\n".join(f"{k}={v}" for k, v in data)
    secret_key = hmac.new(b"WebAppData", str(bot_token).encode("utf-8"), hashlib.sha256).digest()
    computed = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(computed.lower(), received_hash.lower()):
        result["error"] = "invalid signature"
        return result

    fields = dict(data)
    auth_date = parse_int(fields.get("auth_date"), 0, 10 ** 12)
    if auth_date is None:
        result["error"] = "missing auth_date"
        return result
    now_ts = int(utcnow().timestamp())
    if max_age_seconds and (now_ts - auth_date) > int(max_age_seconds):
        result["error"] = "initData expired"
        return result
    if auth_date - now_ts > 300:
        result["error"] = "initData auth_date is in the future"
        return result

    user = None
    if fields.get("user"):
        try:
            user = json.loads(fields["user"])
        except Exception:
            user = None
    if not isinstance(user, dict) or not user.get("id"):
        result["error"] = "missing user"
        return result

    result.update(
        ok=True,
        user=user,
        auth_date=auth_date,
        query_id=fields.get("query_id", ""),
        start_param=fields.get("start_param", ""),
    )
    return result


def request_init_data():
    """Raw initData from the ``X-Telegram-Init-Data`` header (or a JSON body field)."""
    init_data = (request.headers.get("X-Telegram-Init-Data") or "").strip()
    if not init_data and request.method in ("POST", "PUT", "PATCH"):
        body = request.get_json(silent=True)
        if isinstance(body, dict):
            init_data = str(body.get("init_data") or body.get("initData") or "").strip()
    return init_data


def request_telegram_user(conn=None):
    """Verified Telegram user dict for this request, or None."""
    init_data = request_init_data()
    if not init_data:
        return None
    res = verify_telegram_init_data(init_data, _bot_token(conn), INIT_DATA_MAX_AGE)
    return res["user"] if res.get("ok") else None


def admin_telegram_ids(conn=None):
    """All numeric Telegram admin ids (env ADMIN_TELEGRAM_ID + the DB setting)."""
    ids = set()
    raw_env = to_ascii_digits(str(ADMIN_TELEGRAM_ID_ENV or "")).strip()
    for part in re.split(r"[,\s]+", raw_env):
        if part and re.fullmatch(r"\d{1,20}", part):
            ids.add(part)
    if conn is not None:
        try:
            v = to_ascii_digits(str(get_settings(conn).get("admin_telegram_id") or "")).strip()
            if re.fullmatch(r"\d{1,20}", v):
                ids.add(v)
        except Exception:
            pass
    return ids


def telegram_admin_user(conn):
    """Verified Telegram user dict when that user is a configured admin."""
    user = request_telegram_user(conn)
    if not user:
        return None
    if str(user.get("id")) in admin_telegram_ids(conn):
        return user
    return None


# --------------------------------------------------------------------------
# Serialization
# --------------------------------------------------------------------------

def get_settings(conn):
    s = dict(DEFAULT_SETTINGS)
    for r in conn.execute("SELECT key, value FROM settings"):
        if r["key"] != "seeded":
            s[r["key"]] = r["value"]
    return s


def public_settings(s):
    return {
        "price_per_gb": parse_int(s.get("price_per_gb"), 0, 10 ** 9, 1800),
        "price_per_day": parse_int(s.get("price_per_day"), 0, 10 ** 9, 450),
        "device_fee": parse_int(s.get("device_fee"), 0, 10 ** 9, 15000),
        "card_number": s.get("card_number", ""),
        "card_holder": s.get("card_holder", ""),
        "bot_username": s.get("bot_username", ""),
        "panel_connected": bool((s.get("panel_api_url") or "").strip()),
        "bot_connected": bool((s.get("bot_token") or "").strip()),
    }


def admin_settings_payload(s):
    return {
        "price_per_gb": parse_int(s.get("price_per_gb"), 0, 10 ** 9, 1800),
        "price_per_day": parse_int(s.get("price_per_day"), 0, 10 ** 9, 450),
        "device_fee": parse_int(s.get("device_fee"), 0, 10 ** 9, 15000),
        "card_number": s.get("card_number", ""),
        "card_holder": s.get("card_holder", ""),
        "bot_token": s.get("bot_token", ""),
        "panel_api_url": s.get("panel_api_url", ""),
        "admin_pin": s.get("admin_pin", "1234"),
        "bot_username": s.get("bot_username", ""),
        "admin_telegram_id": s.get("admin_telegram_id", ""),
    }


def serialize_plan(row):
    d = dict(row)
    d["active"] = bool(d.get("active", 1))
    return d


def serialize_user(row):
    d = dict(row)
    return {
        "id": d.get("id"),
        "contact": d.get("contact", ""),
        "username": d.get("username", ""),
        "telegram_id": d.get("telegram_id", ""),
        "phone": d.get("phone", ""),
        "status": d.get("status", "active"),
        "created_at": d.get("created_at", ""),
    }


def public_order(row):
    d = dict(row)
    return {
        "id": d["id"],
        "tracking_code": d["tracking_code"],
        "source": d["source"],
        "user_contact_masked": mask_contact(d["user_contact"]),
        "plan_name": d["plan_name"],
        "days": d["days"],
        "gb": d["gb"],
        "devices": d["devices"],
        "location": d["location"],
        "protocol": d["protocol"],
        "price_toman": d["price_toman"],
        "coupon_code": d["coupon_code"],
        "status": d["status"],
        "created_at": d["created_at"],
        "expires_at": d["expires_at"],
        "used_gb": d["used_gb"],
    }


def full_order(row, now=None):
    """Admin/lookup view with computed remaining quota. Links only once approved."""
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


def check_admin(conn):
    pin = (request.headers.get("X-Admin-Pin") or request.args.get("pin") or "").strip()
    if not pin:
        body = request.get_json(silent=True)
        if isinstance(body, dict) and body.get("pin") is not None:
            pin = to_ascii_digits(str(body.get("pin"))).strip()
    settings = get_settings(conn)
    expected = str(settings.get("admin_pin") or "1234")
    if pin and secrets.compare_digest(str(pin), expected):
        return True
    # Verified Telegram admin (Mini App opened by ADMIN_TELEGRAM_ID) skips the PIN.
    return telegram_admin_user(conn) is not None


def require_admin(conn):
    if not check_admin(conn):
        raise ApiError("دسترسی غیرمجاز. لطفاً دوباره با پین مدیر وارد شوید.", 401)


def coupons_list(conn, public=False):
    rows = conn.execute(
        "SELECT c.code, c.percent, c.active, c.created_at, "
        "(SELECT COUNT(*) FROM orders o WHERE UPPER(o.coupon_code)=c.code) AS used "
        "FROM coupons c ORDER BY c.code ASC"
    ).fetchall()
    out = []
    for r in rows:
        if public:
            if r["active"]:
                out.append({"code": r["code"], "percent": int(r["percent"])})
        else:
            out.append(
                {
                    "code": r["code"],
                    "percent": int(r["percent"]),
                    "active": bool(r["active"]),
                    "created_at": r["created_at"],
                    "used": int(r["used"] or 0),
                }
            )
    return out


# --------------------------------------------------------------------------
# Core order creation
# --------------------------------------------------------------------------

def create_order(conn, payload, source="web", tg_user=None):
    payload = payload or {}
    source = "telegram" if source == "telegram" else "web"
    settings = get_settings(conn)
    ps = public_settings(settings)

    raw_plan_id = payload.get("plan_id")
    plan_id = parse_int(raw_plan_id, 1) if raw_plan_id not in (None, "") else None

    if plan_id is not None:
        plan = conn.execute("SELECT * FROM plans WHERE id=? AND active=1", (plan_id,)).fetchone()
        if not plan:
            raise ApiError("پلن انتخابی پیدا نشد یا غیرفعال است.")
        days = int(plan["days"])
        gb = int(plan["gb"])
        devices = int(plan["devices"])
        location = plan["location"]
        protocol = plan["protocol"]
        plan_name = plan["name"]
        plan_ref = plan["id"]
        subtotal = int(plan["price_toman"])
    else:
        days = parse_int(payload.get("days"), MIN_DAYS, MAX_DAYS)
        gb = parse_int(payload.get("gb"), MIN_GB, MAX_GB)
        raw_devices = payload.get("devices")
        devices = parse_int(1 if raw_devices in (None, "") else raw_devices, MIN_DEVICES, MAX_DEVICES)
        location = str(payload.get("location") or "آلمان").strip()
        protocol = str(payload.get("protocol") or "VLESS Reality").strip()
        if days is None:
            raise ApiError(f"مدت زمان باید بین {MIN_DAYS} تا {MAX_DAYS} روز باشد.")
        if gb is None:
            raise ApiError(f"حجم مصرفی باید بین {MIN_GB} تا {MAX_GB} گیگابایت باشد.")
        if devices is None:
            raise ApiError(f"تعداد کاربر همزمان باید بین {MIN_DEVICES} تا {MAX_DEVICES} باشد.")
        if location not in LOCATIONS:
            raise ApiError("لوکیشن سرور انتخاب‌شده معتبر نیست.")
        if protocol not in PROTOCOLS:
            raise ApiError("پروتکل انتخاب‌شده معتبر نیست.")
        subtotal = (
            days * ps["price_per_day"]
            + gb * ps["price_per_gb"]
            + (devices - 1) * ps["device_fee"]
        )
        plan_name = "پلن سفارشی"
        plan_ref = None

    coupon_code = ""
    percent = 0
    raw_coupon = str(payload.get("coupon") or "").strip().upper()
    if raw_coupon:
        crow = conn.execute(
            "SELECT * FROM coupons WHERE UPPER(code)=? AND active=1", (raw_coupon,)
        ).fetchone()
        if not crow:
            raise ApiError("کد تخفیف وارد شده معتبر نیست یا منقضی شده است.")
        coupon_code = crow["code"]
        percent = int(crow["percent"])

    discount = ((subtotal * percent + 50) // 100) if percent else 0
    total = max(0, subtotal - discount)

    contact = normalize_contact(payload.get("user_contact"))
    tg_id = ""
    tg_username = ""
    if tg_user:
        # Identity comes from the verified initData, never from the request body.
        tg_id = to_ascii_digits(str(tg_user.get("id") or "")).strip()
        if not re.fullmatch(r"\d{1,20}", tg_id or ""):
            tg_id = ""
        raw_un = str(tg_user.get("username") or "").strip().lstrip("@")
        if re.fullmatch(r"[A-Za-z0-9_]{3,32}", raw_un):
            tg_username = "@" + raw_un.lower()
        if not contact:
            contact = normalize_contact(tg_username) or (("tg_" + tg_id) if tg_id else None)
    else:
        tg_id = to_ascii_digits(str(payload.get("telegram_id") or "").strip())
        if not re.fullmatch(r"\d{1,20}", tg_id or ""):
            tg_id = ""
    if not contact:
        raise ApiError("آیدی تلگرام (مثل @username) یا شماره تماس معتبر وارد کنید.")

    payment_method = str(payload.get("payment_method") or "card").strip().lower()
    if payment_method not in ("card", "telegram"):
        payment_method = "card"

    now = utcnow()
    tracking = generate_tracking_code(conn)
    sub_link, vless_link = placeholder_links(tracking, location, settings.get("panel_api_url") or "")

    with transaction(conn):
        urow = conn.execute(
            "SELECT * FROM users WHERE LOWER(contact)=LOWER(?)", (contact,)
        ).fetchone()
        if not urow and tg_id:
            urow = conn.execute("SELECT * FROM users WHERE telegram_id=?", (tg_id,)).fetchone()
        if urow:
            user_id = urow["id"]
            if tg_id and not urow["telegram_id"]:
                conn.execute("UPDATE users SET telegram_id=? WHERE id=?", (tg_id, user_id))
            if tg_username and not (urow["username"] or ""):
                conn.execute("UPDATE users SET username=? WHERE id=?", (tg_username, user_id))
        else:
            username = tg_username or (contact if contact.startswith("@") else "")
            phone = contact if (not contact.startswith("@") and not contact.startswith("tg_")) else ""
            cur = conn.execute(
                "INSERT INTO users(username,telegram_id,phone,contact,status,created_at) VALUES(?,?,?,?,?,?)",
                (username, tg_id, phone, contact, "active", iso(now)),
            )
            user_id = cur.lastrowid

        cur = conn.execute(
            "INSERT INTO orders(tracking_code,source,user_id,user_contact,plan_id,plan_name,days,gb,devices,"
            "location,protocol,price_toman,coupon_code,status,sub_link,vless_link,created_at,expires_at,used_gb) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                tracking,
                source,
                user_id,
                contact,
                plan_ref,
                plan_name,
                days,
                gb,
                devices,
                location,
                protocol,
                total,
                coupon_code,
                "pending",
                sub_link,
                vless_link,
                iso(now),
                None,
                0,
            ),
        )
        order_id = cur.lastrowid

    row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    payment = {
        "method": payment_method,
        "card_number": ps["card_number"],
        "card_holder": ps["card_holder"],
        "bot_username": ps["bot_username"],
    }
    breakdown = {
        "subtotal": subtotal,
        "discount": discount,
        "total": total,
        "coupon": coupon_code,
        "percent": percent,
    }
    return row, payment, breakdown


# --------------------------------------------------------------------------
# Error handlers & headers
# --------------------------------------------------------------------------

@app.errorhandler(ApiError)
def handle_api_error(err):
    return jsonify(ok=False, error=err.message), err.status


@app.errorhandler(404)
def handle_404(_err):
    return jsonify(ok=False, error="مسیر مورد نظر پیدا نشد."), 404


@app.errorhandler(405)
def handle_405(_err):
    return jsonify(ok=False, error="متد درخواست مجاز نیست."), 405


@app.errorhandler(500)
def handle_500(_err):
    return jsonify(ok=False, error="خطای داخلی سرور. دوباره تلاش کنید."), 500


@app.after_request
def add_no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    return resp


# --------------------------------------------------------------------------
# Mini App frontend & health check
# --------------------------------------------------------------------------

@app.get("/")
@app.get("/index.html")
def index():
    """Serve the Telegram Mini App frontend (webapp/index.html)."""
    return send_from_directory(WEBAPP_DIR, "index.html")


@app.get("/healthz")
def healthz():
    return jsonify(ok=True, service="vpn-brutal-telegram-miniapp")


# --------------------------------------------------------------------------
# Public routes
# --------------------------------------------------------------------------

@app.get("/api/load")
def api_load():
    conn = get_db()
    try:
        settings = get_settings(conn)
        plans = [
            serialize_plan(r)
            for r in conn.execute("SELECT * FROM plans WHERE active=1 ORDER BY id ASC")
        ]
        orders = [
            public_order(r)
            for r in conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 8")
        ]
        users_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        orders_total = conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
        approved = conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(gb),0) AS g FROM orders WHERE status='approved'"
        ).fetchone()
        stats = {
            "customers": users_count,
            "orders_total": orders_total,
            "active_subs": approved["c"],
            "traffic_gb": int(approved["g"] or 0),
            "servers": 12,
            "uptime": 99.9,
            "ping_ms": 18,
            "locations": len(LOCATIONS),
        }
        tg_user = request_telegram_user(conn)
        return jsonify(
            ok=True,
            plans=plans,
            settings=public_settings(settings),
            coupons=coupons_list(conn, public=True),
            stats=stats,
            orders=orders,
            locations=LOCATIONS,
            protocols=PROTOCOLS,
            platform="telegram" if tg_user else "web",
            telegram_user=(
                {
                    "id": tg_user.get("id"),
                    "username": tg_user.get("username", ""),
                    "first_name": tg_user.get("first_name", ""),
                }
                if tg_user else None
            ),
            is_telegram_admin=bool(tg_user and str(tg_user.get("id")) in admin_telegram_ids(conn)),
        )
    finally:
        conn.close()


@app.post("/api/order")
def api_order():
    conn = get_db()
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError("داده‌های سفارش معتبر نیست.")
        # Orders placed inside the Telegram Mini App carry verified initData.
        tg_user = request_telegram_user(conn)
        row, payment, breakdown = create_order(
            conn, data, source=("telegram" if tg_user else "web"), tg_user=tg_user
        )
        now = utcnow()
        order_out = full_order(row, now)
        order_out["sub_link"] = ""  # locked until the order is approved
        order_out["vless_link"] = ""
        return jsonify(
            ok=True,
            order=order_out,
            payment=payment,
            breakdown=breakdown,
            message="سفارش ثبت شد. کد پیگیری را نگه دارید و پس از پرداخت، رسید را ارسال کنید.",
        )
    finally:
        conn.close()


@app.get("/api/lookup")
def api_lookup():
    conn = get_db()
    try:
        raw = (request.args.get("q") or "").strip()
        if not raw:
            raise ApiError("کد پیگیری یا آیدی تلگرام را وارد کنید.")
        now = utcnow()

        order_row = conn.execute(
            "SELECT * FROM orders WHERE UPPER(tracking_code)=UPPER(?)", (raw,)
        ).fetchone()

        user_row = None
        if order_row:
            rows = [order_row]
            if order_row["user_id"]:
                user_row = conn.execute(
                    "SELECT * FROM users WHERE id=?", (order_row["user_id"],)
                ).fetchone()
        else:
            raw_digits = to_ascii_digits(raw).strip()
            c = normalize_contact(raw)
            if not c and re.fullmatch(r"\d{1,20}", raw_digits):
                # Telegram numeric ids (used by the Mini App "My Subscriptions" tab).
                c = raw_digits
            if not c:
                c = normalize_contact("@" + raw.lstrip("@"))
            if not c:
                raise ApiError(
                    "کد پیگیری یا آیدی معتبر نیست. مثال: VPN-7K2M9Q یا @username یا 09123456789."
                )
            user_row = conn.execute(
                "SELECT * FROM users WHERE LOWER(contact)=LOWER(?)", (c,)
            ).fetchone()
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
                    "SELECT * FROM orders WHERE LOWER(user_contact)=LOWER(?) ORDER BY id DESC",
                    (c,),
                ).fetchall()
            if not rows:
                raise ApiError("اشتراکی با این کد پیگیری یا آیدی پیدا نشد.", 404)

        user_out = serialize_user(user_row) if user_row else None
        orders_out = [full_order(r, now) for r in rows]
        if user_row and user_row["status"] == "suspended":
            for o in orders_out:
                o["is_suspended"] = True
        message = ""
        if user_row and user_row["status"] == "suspended":
            message = "حساب شما توسط مدیر معلق شده است."
        return jsonify(ok=True, query=raw, user=user_out, orders=orders_out, message=message)
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Admin auth
# --------------------------------------------------------------------------

@app.post("/api/admin/login")
def api_admin_login():
    conn = get_db()
    try:
        data = request.get_json(silent=True) or {}
        tg_admin = telegram_admin_user(conn)
        if tg_admin:
            return jsonify(
                ok=True,
                telegram_admin=True,
                message="ورود موفق با حساب تلگرام مدیر؛ خوش آمدید!",
            )
        pin = to_ascii_digits(str(data.get("pin") or "")).strip()
        settings = get_settings(conn)
        expected = str(settings.get("admin_pin") or "1234")
        if not pin:
            raise ApiError("پین مدیر را وارد کنید.", 400)
        if not secrets.compare_digest(pin, expected):
            raise ApiError("پین مدیر نادرست است.", 401)
        return jsonify(ok=True, message="ورود موفق؛ خوش آمدید مدیر!")
    finally:
        conn.close()


@app.get("/api/admin/overview")
def api_admin_overview():
    conn = get_db()
    try:
        require_admin(conn)
        now = utcnow()
        settings = get_settings(conn)
        order_rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
        user_rows = conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
        plan_rows = conn.execute("SELECT * FROM plans ORDER BY id ASC").fetchall()

        orders = [full_order(r, now) for r in order_rows]
        approved = [o for o in orders if o["status"] == "approved"]
        pending = [o for o in orders if o["status"] == "pending"]
        rejected = [o for o in orders if o["status"] == "rejected"]
        web_orders = [o for o in orders if o["source"] == "web"]
        tg_orders = [o for o in orders if o["source"] == "telegram"]

        users = []
        for u in user_rows:
            d = serialize_user(u)
            u_orders = [o for o in orders if o["user_id"] == u["id"]]
            d["orders_count"] = len(u_orders)
            d["approved_count"] = sum(1 for o in u_orders if o["status"] == "approved")
            d["total_spent"] = sum(int(o["price_toman"]) for o in u_orders if o["status"] == "approved")
            latest = next((o for o in u_orders if o["status"] == "approved"), None)
            if latest:
                d["subscription"] = {
                    "order_id": latest["id"],
                    "tracking_code": latest["tracking_code"],
                    "plan_name": latest["plan_name"],
                    "days": latest["days"],
                    "gb": latest["gb"],
                    "remaining_days": latest["remaining_days"],
                    "remaining_gb": latest["remaining_gb"],
                    "expires_at": latest["expires_at"],
                    "expired": latest["expired"],
                }
            else:
                d["subscription"] = None
            users.append(d)

        decided = len(approved) + len(rejected)
        stats = {
            "revenue_total": sum(o["price_toman"] for o in approved),
            "revenue_pending": sum(o["price_toman"] for o in pending),
            "revenue_web": sum(o["price_toman"] for o in approved if o["source"] == "web"),
            "revenue_telegram": sum(o["price_toman"] for o in approved if o["source"] == "telegram"),
            "orders_total": len(orders),
            "orders_pending": len(pending),
            "orders_approved": len(approved),
            "orders_rejected": len(rejected),
            "web_orders": len(web_orders),
            "telegram_orders": len(tg_orders),
            "web_approved": sum(1 for o in approved if o["source"] == "web"),
            "telegram_approved": sum(1 for o in approved if o["source"] == "telegram"),
            "users_total": len(user_rows),
            "active_users": sum(1 for u in user_rows if u["status"] == "active"),
            "suspended_users": sum(1 for u in user_rows if u["status"] == "suspended"),
            "active_subscriptions": sum(1 for o in approved if not o.get("expired")),
            "traffic_sold_gb": sum(int(o["gb"]) for o in approved),
            "traffic_used_gb": round(sum(float(o["used_gb"] or 0) for o in approved), 1),
            "approval_rate": round(len(approved) * 100 / decided) if decided else 0,
            "avg_order_value": round(sum(o["price_toman"] for o in approved) / len(approved)) if approved else 0,
        }
        return jsonify(
            ok=True,
            stats=stats,
            orders=orders,
            users=users,
            coupons=coupons_list(conn),
            plans=[serialize_plan(r) for r in plan_rows],
            settings=admin_settings_payload(settings),
            server_time=iso(now),
            telegram_admin=telegram_admin_user(conn) is not None,
        )
    finally:
        conn.close()


@app.post("/api/admin/order/<int:order_id>/status")
def api_admin_order_status(order_id):
    conn = get_db()
    try:
        require_admin(conn)
        data = request.get_json(silent=True) or {}
        target = str(data.get("status") or "").strip().lower()
        if target not in ("approved", "rejected"):
            raise ApiError("وضعیت ارسالی معتبر نیست.")
        row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not row:
            raise ApiError("سفارش پیدا نشد.", 404)
        now = utcnow()
        current = row["status"]
        settings = get_settings(conn)

        if target == current:
            out = full_order(row, now)
            return jsonify(
                ok=True,
                changed=False,
                order=out,
                message="وضعیت این سفارش از قبل همین بود.",
            )

        if target == "approved":
            expires = now + timedelta(days=int(row["days"]))
            sub, vless = provision_subscription(row, settings)
            with transaction(conn):
                conn.execute(
                    "UPDATE orders SET status='approved', expires_at=?, sub_link=?, vless_link=?, used_gb=0 "
                    "WHERE id=?",
                    (iso(expires), sub, vless, order_id),
                )
                if row["user_id"]:
                    conn.execute(
                        "UPDATE users SET status='active' WHERE id=?", (row["user_id"],)
                    )
            updated = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
            return jsonify(
                ok=True,
                changed=True,
                order=full_order(updated, now),
                message="اشتراک با موفقیت صادر و فعال شد.",
            )

        # target == "rejected"
        if current == "approved":
            raise ApiError("سفارش تاییدشده قابل رد کردن نیست.", 400)
        with transaction(conn):
            conn.execute("UPDATE orders SET status='rejected' WHERE id=?", (order_id,))
        updated = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        return jsonify(
            ok=True,
            changed=True,
            order=full_order(updated, now),
            message="سفارش رد شد.",
        )
    finally:
        conn.close()


@app.post("/api/admin/user/update")
def api_admin_user_update():
    conn = get_db()
    try:
        require_admin(conn)
        data = request.get_json(silent=True) or {}
        user_id = parse_int(data.get("user_id"), 1)
        if user_id is None:
            raise ApiError("شناسه کاربر معتبر نیست.")
        user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not user:
            raise ApiError("کاربر پیدا نشد.", 404)
        now = utcnow()

        action = str(data.get("action") or "").strip().lower()
        if data.get("delete") is True or action == "delete":
            with transaction(conn):
                conn.execute("DELETE FROM orders WHERE user_id=?", (user_id,))
                conn.execute("DELETE FROM users WHERE id=?", (user_id,))
            return jsonify(
                ok=True,
                deleted=True,
                user_id=user_id,
                message="کاربر و سفارش‌هایش حذف شد.",
            )

        extend_days = 0
        add_gb = 0
        if data.get("extend_days") not in (None, ""):
            extend_days = parse_int(data.get("extend_days"), 0, 3650)
            if extend_days is None:
                raise ApiError("مقدار تمدید روز معتبر نیست.")
        elif action == "extend_days":
            extend_days = parse_int(data.get("days"), 0, 3650, 30)
        if data.get("add_gb") not in (None, ""):
            add_gb = parse_int(data.get("add_gb"), 0, 10000)
            if add_gb is None:
                raise ApiError("مقدار حجم اضافه معتبر نیست.")
        elif action == "add_gb":
            add_gb = parse_int(data.get("gb"), 0, 10000, 20)

        new_status = str(data.get("status") or "").strip().lower()
        if action == "toggle":
            new_status = "suspended" if user["status"] == "active" else "active"
        if new_status and new_status not in ("active", "suspended", "expired"):
            raise ApiError("وضعیت کاربر معتبر نیست.")

        if not extend_days and not add_gb and not new_status:
            raise ApiError("هیچ تغییری برای اعمال مشخص نشده است.")

        latest = conn.execute(
            "SELECT * FROM orders WHERE user_id=? AND status='approved' ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        if (extend_days or add_gb) and not latest:
            raise ApiError("این کاربر اشتراک تاییدشده‌ای ندارد که تمدید شود.")

        parts = []
        with transaction(conn):
            if extend_days or add_gb:
                exp = parse_iso(latest["expires_at"]) or now
                base = exp if exp > now else now
                new_exp = base + timedelta(days=extend_days)
                new_gb = int(latest["gb"]) + add_gb
                conn.execute(
                    "UPDATE orders SET expires_at=?, gb=? WHERE id=?",
                    (iso(new_exp), new_gb, latest["id"]),
                )
                if extend_days:
                    parts.append(f"{extend_days} روز به اشتراک اضافه شد")
                if add_gb:
                    parts.append(f"{add_gb} گیگابایت به حجم اضافه شد")
            if new_status:
                conn.execute("UPDATE users SET status=? WHERE id=?", (new_status, user_id))
                status_fa = {"active": "فعال", "suspended": "معلق", "expired": "منقضی"}[new_status]
                parts.append(f"وضعیت کاربر به «{status_fa}» تغییر کرد")

        updated_user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        sub_row = None
        if latest:
            latest2 = conn.execute("SELECT * FROM orders WHERE id=?", (latest["id"],)).fetchone()
            lo = full_order(latest2, now)
            sub_row = {
                "order_id": lo["id"],
                "tracking_code": lo["tracking_code"],
                "gb": lo["gb"],
                "days": lo["days"],
                "remaining_days": lo["remaining_days"],
                "remaining_gb": lo["remaining_gb"],
                "expires_at": lo["expires_at"],
                "expired": lo["expired"],
            }
        return jsonify(
            ok=True,
            message="؛ ".join(parts) + ".",
            user=serialize_user(updated_user),
            subscription=sub_row,
        )
    finally:
        conn.close()


@app.post("/api/admin/coupon")
def api_admin_coupon():
    conn = get_db()
    try:
        require_admin(conn)
        data = request.get_json(silent=True) or {}
        action = str(data.get("action") or "add").strip().lower()
        code = str(data.get("code") or "").strip().upper().replace(" ", "")

        if action == "delete":
            if not code:
                raise ApiError("کد تخفیف را مشخص کنید.")
            cur = conn.execute("DELETE FROM coupons WHERE code=?", (code,))
            if cur.rowcount == 0:
                raise ApiError("کد تخفیف پیدا نشد.", 404)
            return jsonify(
                ok=True,
                message=f"کد تخفیف {code} حذف شد.",
                coupons=coupons_list(conn),
            )

        if not re.fullmatch(r"[A-Z0-9_-]{3,20}", code or ""):
            raise ApiError("کد تخفیف باید ۳ تا ۲۰ کاراکتر انگلیسی، عدد یا خط تیره باشد.")
        percent = parse_int(data.get("percent"), 1, 90)
        if percent is None:
            raise ApiError("درصد تخفیف باید عددی بین ۱ تا ۹۰ باشد.")
        existed = conn.execute("SELECT 1 FROM coupons WHERE code=?", (code,)).fetchone()
        with transaction(conn):
            conn.execute(
                "INSERT INTO coupons(code,percent,active,created_at) VALUES(?,?,1,?) "
                "ON CONFLICT(code) DO UPDATE SET percent=excluded.percent, active=1",
                (code, percent, iso(utcnow())),
            )
        return jsonify(
            ok=True,
            message="کد تخفیف به‌روزرسانی شد." if existed else "کد تخفیف اضافه شد.",
            coupons=coupons_list(conn),
        )
    finally:
        conn.close()


@app.post("/api/admin/settings")
def api_admin_settings():
    conn = get_db()
    try:
        require_admin(conn)
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError("داده‌های تنظیمات معتبر نیست.")

        updates = {}
        errors = []

        int_rules = {
            "price_per_gb": (1, 10_000_000, "قیمت هر گیگابایت"),
            "price_per_day": (1, 10_000_000, "قیمت هر روز"),
            "device_fee": (0, 10_000_000, "هزینه دستگاه اضافه"),
        }
        for key, (lo, hi, label) in int_rules.items():
            if key in data:
                v = parse_int(data.get(key), lo, hi)
                if v is None:
                    errors.append(f"{label} باید عددی بین {lo:,} تا {hi:,} باشد.")
                else:
                    updates[key] = str(v)

        if "card_number" in data:
            v = to_ascii_digits(str(data.get("card_number") or "").strip())
            digits = re.sub(r"\D", "", v)
            if not (8 <= len(digits) <= 24):
                errors.append("شماره کارت باید بین ۸ تا ۲۴ رقم باشد.")
            else:
                updates["card_number"] = v

        if "card_holder" in data:
            v = str(data.get("card_holder") or "").strip()
            if not (1 <= len(v) <= 64):
                errors.append("نام صاحب کارت را وارد کنید (حداکثر ۶۴ کاراکتر).")
            else:
                updates["card_holder"] = v

        if "bot_token" in data:
            v = str(data.get("bot_token") or "").strip()
            if len(v) > 200:
                errors.append("توکن ربات بیش از حد طولانی است.")
            else:
                updates["bot_token"] = v

        if "bot_username" in data:
            v = str(data.get("bot_username") or "").strip()
            if v and not v.startswith("@"):
                v = "@" + v.lstrip("@")
            if len(v) > 64:
                errors.append("نام کاربری ربات بیش از حد طولانی است.")
            else:
                updates["bot_username"] = v

        if "admin_telegram_id" in data:
            v = to_ascii_digits(str(data.get("admin_telegram_id") or "").strip())
            if v and not re.fullmatch(r"\d{1,20}", v):
                errors.append("آیدی عددی تلگرام مدیر باید فقط رقم باشد.")
            else:
                updates["admin_telegram_id"] = v

        if "panel_api_url" in data:
            v = str(data.get("panel_api_url") or "").strip()
            if v and not re.match(r"^https?://", v):
                errors.append("آدرس پنل باید با http:// یا https:// شروع شود.")
            elif len(v) > 300:
                errors.append("آدرس پنل بیش از حد طولانی است.")
            else:
                updates["panel_api_url"] = v

        if "admin_pin" in data:
            v = to_ascii_digits(str(data.get("admin_pin") or "").strip())
            if not (v.isdigit() and 4 <= len(v) <= 8):
                errors.append("پین مدیر باید ۴ تا ۸ رقم باشد.")
            else:
                updates["admin_pin"] = v

        if errors:
            raise ApiError(" ".join(errors))
        if not updates:
            raise ApiError("هیچ تنظیمی برای ذخیره ارسال نشده است.")

        with transaction(conn):
            for k, v in updates.items():
                conn.execute(
                    "INSERT INTO settings(key,value) VALUES(?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (k, v),
                )
        new_settings = get_settings(conn)
        return jsonify(
            ok=True,
            message="تنظیمات ذخیره شد.",
            settings=admin_settings_payload(new_settings),
            public_settings=public_settings(new_settings),
        )
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Local development entry point (the mini-app backend imports `app`)
# --------------------------------------------------------------------------

if __name__ == "__main__":
    app.run(
        host=os.environ.get("WEBAPP_HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8080")),
        debug=False,
    )
