# 🛡️ VPN BRUTAL — مینی‌اپ تلگرام + ربات (Telegram Mini App)

بسته‌ی کامل و مستقل **Telegram Mini App (WebApp) + ربات تلگرام** برای فروش و مدیریت اشتراک VPN، با همان طراحی **Neo-Brutalist فارسی** پنل قبلی (کاغذ شطرنجی `#F4F4F0`، حاشیه‌های ۳ پیکسلی مشکی، سایه سخت `5px 5px 0 #000`، سبز اسیدی `#CCFF00`، زرد `#FFE600`، قرمز `#FF4D6D` و آبی `#3A86FF`).

دیگر خبری از وب‌سایت جدا نیست: همه‌چیز داخل تلگرام باز می‌شود — دکمه‌ی مینی‌اپ در ربات و منوی همیشگی کنار چت، سه تب فروشگاه / اشتراک من / پنل ادمین، تایید پرداخت با رسید در ربات، و یک دیتابیس SQLite مشترک بین مینی‌اپ و ربات.

---

## 📦 فایل‌های بسته

```
vpn-telegram-miniapp/
├── webapp/
│   └── index.html      # فرانت‌اند مینی‌اپ تلگرام (طراحی بروتالیست + اتصال Telegram.WebApp)
├── server.py           # بک‌اند Flask: سرو index.html + همه /api/* + تایید initData
├── bot.py              # ربات تلگرام (python-telegram-bot v20+): دکمه WebApp، رسید، تایید، Marzban
├── run.py              # اجرای هم‌زمان سرور Flask و ربات در یک پروسه (یا RUN_MODE=web / bot)
├── requirements.txt    # وابستگی‌ها
├── .env.example        # نمونه فایل تنظیمات (کپی کنید به .env)
├── Procfile            # `web: python run.py` (Render / Railway / Heroku-style)
├── Dockerfile          # ایمیج آماده برای VPS / Cloud Run / هر جای دیگر
└── README.md           # همین راهنما
```

---

## ✨ امکانات

### مینی‌اپ (`webapp/index.html`)
- **همان طراحی بروتالیست قبلی**، موبایل‌محور و راست‌به‌چپ، با `env(safe-area-inset-bottom)` برای گوشی‌های ناچ‌دار.
- **اتصال کامل به `telegram-web-app.js`**:
  - `Telegram.WebApp.ready()` و `expand()` در آغاز؛ رنگ هدر مشکی و پس‌زمینه `#F4F4F0`.
  - خواندن `initData` و `initDataUnsafe.user`؛ **پر شدن خودکار** آیدی `@username`، نام و `telegram_id` در فرم سفارش و تب «اشتراک من» تا سفارش‌ها بلافاصله دیده شوند.
  - ارسال هدر **`X-Telegram-Init-Data`** در همه‌ی درخواست‌های API (عادی و ادمین).
  - **هپتیک** (`HapticFeedback.impactOccurred('light')`) روی کلیک دکمه‌های بروتالیست.
  - **اجرای عادی در مرورگر** (برای تست محلی): بدون تلگرام هم همه‌چیز کار می‌کند؛ `tgUser` خالی است و آیدی/شماره را دستی وارد می‌کنید.
- **تب ۱ — فروشگاه و ساخت پلن سفارشی**: ۳ پلن آماده (اقتصادی، گیمینگ، حرفه‌ای)، اسلایدر/دکمه‌های ۷ تا ۳۶۵ روز، ۱۰ تا ۵۰۰ گیگ، ۱ تا ۵ کاربر هم‌زمان، ۵ لوکیشن، `VLESS Reality` / `VMess`، کدهای تخفیف `WELCOME20` و `YALDA15`، پیش‌فاکتور زنده و تسویه.
  - پس از ثبت سفارش، دکمه‌ی **«باز کردن ربات و ارسال رسید پرداخت»** با لینک `https://t.me/<bot_username>?start=pay_<ORDER_CODE>` (در تلگرام با `openTelegramLink`) شما را مستقیم به ربات می‌برد تا عکس رسید را بفرستید.
- **تب ۲ — اشتراک من**: جستجو با کد پیگیری، `@username`، شماره موبایل یا **شناسه‌ی عددی تلگرام**؛ نمایش حجم/روز باقی‌مانده، لینک Sub و لینک VLESS، کپی با fallback و مودال کپی دستی، و **تمدید یک‌کلیک**.
- **تب ۳ — پنل ادمین**:
  - ورود با پین (پیش‌فرض `1234`) + دکمه‌ی «ورود سریع با پین دمو».
  - **شناسایی خودکار مدیر از تلگرام**: اگر مینی‌اپ را با حسابی باز کنید که `telegram_id` آن در `ADMIN_TELEGRAM_ID` یا تنظیمات «آیدی عددی تلگرام مدیر» باشد، با تایید `initData` در سرور، پنل **بدون پین** باز می‌شود (دکمه‌ی «ورود خودکار با حساب تلگرام» هم در صفحه‌ی ورود هست).
  - مدیریت سفارش‌های در انتظار (تایید/رد)، کاربران (تمدید روز، حجم اضافه، تعلیق/فعال‌سازی، حذف)، کدهای تخفیف و تنظیمات قیمت/کارت/ربات/Marzban/امنیت.

### سرور (`server.py`)
- سرو `webapp/index.html` در `/` (و `/index.html`) و `/healthz`.
- همه‌ی مسیرهای API قبلی با همان اسکیمای SQLite (`vpn_panel.db`):
  - عمومی: `GET /api/load`، `POST /api/order`، `GET /api/lookup?q=...`
  - ادمین: `POST /api/admin/login`، `GET /api/admin/overview`، `POST /api/admin/order/<id>/status`، `POST /api/admin/user/update`، `POST /api/admin/coupon`، `POST /api/admin/settings`
- **`verify_telegram_init_data(init_data, bot_token)`**: تایید امضای `initData` با HMAC-SHA256 طبق مستندات تلگرام (کلید `HMAC_SHA256("WebAppData", bot_token)`، رشته‌ی مرتب‌شده‌ی `key=value`ها، بررسی `auth_date` و انقضا). در صورت معتبر بودن و وجود `user.id` در لیست مدیران (`ADMIN_TELEGRAM_ID` یا تنظیمات)، مسیرهای ادمین **بدون پین** باز می‌شوند؛ ورود با پین `1234` هم مثل قبل کار می‌کند.
- توکن ربات برای تایید `initData`: ابتدا `BOT_TOKEN` از محیط، سپس (اگر خالی بود) فیلد `bot_token` در تنظیمات پنل.
- ثبت `telegram_id` روی کاربر/سفارش‌هایی که از مینی‌اپ تلگرام ثبت می‌شوند (`source = 'telegram'` وقتی `initData` معتبر باشد) تا `/api/lookup` و اطلاع‌رسانی ربات مستقیم کار کنند.
- دیتابیس: `VPN_DB_PATH` (پیش‌فرض `vpn_panel.db` کنار `server.py`/`bot.py`) — دقیقاً همان جدول‌های `bot.py`: `settings`, `plans`, `coupons`, `users`, `orders`.
- `VPN_SEED_DEMO=0` تا در استقرار واقعی، داده‌های نمونه (کاربر/سفارش دمو) ساخته نشوند (پلن‌ها و کدهای تخفیف همچنان ساخته می‌شوند).

### ربات (`bot.py`)
- بر پایه‌ی `python-telegram-bot` نسخه ۲۰ به بالا و همان جریان‌های قبلی:
  - **دکمه‌ی شیشه‌ای `🚀 باز کردن مینی‌اپ فروشگاه`** (`web_app=WebAppInfo(url=WEBAPP_URL)`) در `/start`، `/menu` و `/app` — فقط وقتی `WEBAPP_URL` تنظیم و `https://` باشد.
  - **`set_chat_menu_button` با `MenuButtonWebApp`** در شروع ربات تا منوی همیشگی کنار چت هم مینی‌اپ را باز کند.
  - اگر `WEBAPP_URL` تنظیم نشده باشد، همه‌ی خرید و پیگیری از منوی خود ربات کار می‌کند و `/help` / `/app` توضیح می‌دهند که مدیر باید `WEBAPP_URL` را بگذارد.
- خرید پلن آماده و سفارشی (۵ مرحله)، کد تخفیف، پیگیری، ارسال رسید (عکس/فایل/متن) برای مدیر با دکمه‌های `✅ تایید و صدور اشتراک` / `❌ رد`، `/start pay_<CODE>`، `/lookup`، `/admin`، `/pending`، `/id`، `/help`.
- صدور لینک Sub / VLESS نمونه یا واقعی با **Marzban** (`panel_api_url` + `MARZBAN_USERNAME` / `MARZBAN_PASSWORD`).
- اطلاع‌رسانی نتیجه‌ی تایید/رد به مشتری در تلگرام (سفارش‌های مینی‌اپ هم چون `telegram_id` دارند، لینک‌ها را در چت ربات می‌گیرند).

---

## ⚙️ نصب و اجرای محلی

### پیش‌نیاز
- Python 3.10 یا بالاتر
- یک ربات از [@BotFather](https://t.me/BotFather) با توکن

```bash
unzip vpn-brutal-telegram-miniapp.zip -d vpn-telegram-miniapp
cd vpn-telegram-miniapp

python3 -m venv .venv
source .venv/bin/activate          # ویندوز: .venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env
```

### تنظیم `.env`

| متغیر | توضیح |
|---|---|
| `BOT_TOKEN` | توکن ربات از BotFather (اجباری) — همان توکن برای تایید `initData` مینی‌اپ هم استفاده می‌شود |
| `ADMIN_TELEGRAM_ID` | آیدی عددی تلگرام مدیر (با `/id` در ربات ببینید). دریافت رسیدها و ورود خودکار به پنل ادمین مینی‌اپ |
| `WEBAPP_URL` | آدرس **HTTPS** همین سرور، بدون `/` انتهایی؛ مثلاً `https://vpn.example.com` |
| `PORT` | پورت سرور وب (پیش‌فرض `8080`) |
| `WEBAPP_HOST` | آدرس Bind (پیش‌فرض `0.0.0.0`) |
| `VPN_DB_PATH` | مسیر فایل SQLite مشترک؛ خالی = `vpn_panel.db` کنار کد |
| `VPN_SEED_DEMO` | `1` (پیش‌فرض) داده‌ی دمو می‌سازد؛ `0` برای شروع تمیز |
| `MARZBAN_USERNAME` / `MARZBAN_PASSWORD` | اختیاری؛ اتصال واقعی به Marzban |
| `RUN_MODE` | `all` (پیش‌فرض: وب + ربات) \| `web` \| `bot` |

### اجرا در یک دستور

```bash
python run.py
```

- سرور مینی‌اپ روی `http://0.0.0.0:8080` بالا می‌آید (تست در مرورگر: `http://localhost:8080` — بدون تلگرام هم کار می‌کند).
- ربات هم‌زمان با polling اجرا می‌شود. در تلگرام `/start` یا `/app` را بزنید.
- برای تست سریع در مرورگر گوشی با HTTPS (بدون سرور):

```bash
# در ترمینال ۱
python run.py

# در ترمینال ۲ (یکی از این دو)
cloudflared tunnel --url http://localhost:8080
# یا
ngrok http 8080
```

آدرس `https://...` که cloudflared/ngrok می‌دهد را در `WEBAPP_URL` بگذارید و دوباره `python run.py` را اجرا کنید؛ حالا دکمه‌ی مینی‌اپ در ربات ظاهر می‌شود.

### جدا کردن وب و ربات (اختیاری)

```bash
# سرور وب با gunicorn
RUN_MODE=web gunicorn -w 1 --threads 8 -b 0.0.0.0:8080 server:app

# ربات در پروسه‌ی دیگر
RUN_MODE=bot python bot.py
```

> فقط **یک نسخه** از ربات با یک توکن اجرا شود (دو نسخه هم‌زمان خطای `409 Conflict` می‌دهد).

---

## 🚀 استقرار (Deploy) با HTTPS

تلگرام برای مینی‌اپ فقط **HTTPS معتبر** قبول می‌کند. هر جایی که سرور شما HTTPS دارد (Liara، VPS + Caddy/Nginx، Render، Railway و…) کار می‌کند.

### الف) Liara (ایران)
1. پروژه‌ی جدید از نوع **Docker** یا **Python** بسازید و فایل‌های بسته را (یا مخزن گیت) وصل کنید. با Dockerfile موجود، Liara ایمیج را می‌سازد و `python run.py` را اجرا می‌کند.
2. متغیرهای محیطی در پنل Liara: `BOT_TOKEN`، `ADMIN_TELEGRAM_ID`، `WEBAPP_URL`، `VPN_DB_PATH=/data/vpn_panel.db` (و در صورت نیاز `VPN_SEED_DEMO=0`).
3. **دیسک (Disk)** پایدار به مسیر `/data` وصل کنید تا `vpn_panel.db` بین ری‌استارت‌ها بماند.
4. پورت داخل کانتینر همان `PORT` است که Liara ست می‌کند؛ دامنه‌ی HTTPS (مثل `https://vpn-brutal.liara.run`) را در `WEBAPP_URL` بگذارید.
5. در پنل Liara «Always On / همیشه روشن» را فعال کنید تا ربات خاموش نشود.

### ب) VPS (اوبونتو + systemd + Caddy/Nginx)
```bash
sudo apt update && sudo apt install -y python3-venv nginx
sudo mkdir -p /opt/vpn-brutal && sudo chown $USER /opt/vpn-brutal
# فایل‌های بسته را در /opt/vpn-brutal کپی کنید
cd /opt/vpn-brutal
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env      # BOT_TOKEN, ADMIN_TELEGRAM_ID, WEBAPP_URL=https://vpn.example.com
.venv/bin/python run.py                # تست اولیه
```

نمونه‌ی سرویس systemd (`/etc/systemd/system/vpn-brutal.service`):

```ini
[Unit]
Description=VPN BRUTAL Telegram Mini App + Bot
After=network-online.target

[Service]
WorkingDirectory=/opt/vpn-brutal
ExecStart=/opt/vpn-brutal/.venv/bin/python /opt/vpn-brutal/run.py
EnvironmentFile=/opt/vpn-brutal/.env
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now vpn-brutal
```

برای HTTPS با **Caddy** (`/etc/caddy/Caddyfile`) فقط این دو خط:

```
vpn.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

یا با **Nginx** + certbot: `proxy_pass http://127.0.0.1:8080;` و `proxy_set_header X-Telegram-Init-Data $http_x_telegram_init_data;` (هدرها به‌صورت پیش‌فرض پاس می‌شوند).

### ج) Render / Railway
- **Railway**: مخزن را وصل کنید یا با `railway up` دیپلوی کنید؛ Dockerfile خودش تشخیص داده می‌شود. متغیرها: `BOT_TOKEN`، `ADMIN_TELEGRAM_ID`، `WEBAPP_URL` (دامنه‌ی تولیدی Railway)، `VPN_DB_PATH=/data/vpn_panel.db`. یک **Volume** به `/data` وصل کنید. برای اینکه ربات هم اجرا شود، سرویس تک‌پروسه‌ای (`python run.py`) بگذارید — نیازی به `Procfile` نیست.
- **Render**: نوع سرویس **Web Service** با Build `pip install -r requirements.txt` و Start `python run.py` (همان `Procfile` هم کار می‌کند). پورت را از `PORT` بخوانید (کد همین کار را می‌کند). برای ماندگاری دیتابیس، یک **Persistent Disk** به `/data` وصل کنید و `VPN_DB_PATH=/data/vpn_panel.db` بگذارید. دامنه‌ی `https://<service>.onrender.com` را در `WEBAPP_URL` قرار دهید.
  - نکته: پلن رایگان Render بعد از مدتی بی‌کاری سرویس را خواب می‌کند و ربات آفلاین می‌شود؛ برای ربات همیشه‌روشن از پلن رایگان استفاده نکنید (یا ربات را جدا روی VPS اجرا کنید).

### د) Docker (هر جا)
```bash
docker build -t vpn-brutal-miniapp .
docker run -d --name vpn-brutal \
  --env-file .env \
  -p 8080:8080 \
  -v vpn-data:/data \
  -e VPN_DB_PATH=/data/vpn_panel.db \
  vpn-brutal-miniapp
```

---

## 🤖 تنظیم مینی‌اپ در @BotFather

دو راه (هر دو اختیاری‌اند، چون خود ربات هم دکمه و منوی مینی‌اپ را ست می‌کند؛ اما ثبت در BotFather باعث می‌شود مینی‌اپ به حساب ربات وصل و از پروفایل/منوی تلگرام هم قابل باز شدن شود):

1. **معرفی مینی‌اپ (newapp)** — در چت با [@BotFather](https://t.me/BotFather):
   - `/newapp` ← ربات خود را انتخاب کنید
   - عنوان: مثلاً `VPN BRUTAL`
   - توضیح و عکس (۴۰۰×۴۰۰)
   - آپلود عکس ۶۴۰×۳۶۰ (GIF/JPEG)
   - **Web App URL**: همان `WEBAPP_URL` (مثلاً `https://vpn.example.com`)
   - Short name: مثلاً `shop` ← لینک مستقیم می‌شود `https://t.me/<bot_username>/shop`
2. **تنظیم دکمه‌ی منو (setmenubutton)**:
   - `/setmenubutton` ← انتخاب ربات ← آدرس `https://vpn.example.com` ← متن دکمه مثلاً `🛍 فروشگاه`
   - این همان کاری است که ربات هنگام روشن شدن با `set_chat_menu_button` انجام می‌دهد (اگر `WEBAPP_URL` تنظیم باشد). دستی هم می‌توانید با `/mybots` ← ربات ← *Bot Settings → Menu Button* تغییر دهید.

> ⚠️ آدرس باید **HTTPS معتبر با گواهی تأییدشده** باشد. آدرس‌های IP خام یا self-signed قبول نمی‌شوند. بعد از تغییر `WEBAPP_URL` ربات را یک بار ری‌استارت کنید تا دکمه/منو به‌روز شوند.

---

## 🔁 جریان کامل خرید در مینی‌اپ + ربات

1. کاربر در تلگرام دکمه‌ی **🚀 باز کردن مینی‌اپ فروشگاه** را می‌زند ← `webapp/index.html` باز می‌شود و `initData` را در هدر همه‌ی درخواست‌ها می‌فرستد.
2. آیدی `@username` و شناسه‌ی تلگرام در فرم خودکار پر می‌شوند؛ پلن آماده یا سفارشی را انتخاب و سفارش را ثبت می‌کند ← `POST /api/order` با `initData` معتبر ← سفارش با `source='telegram'` و `telegram_id` روی کاربر ثبت می‌شود و کد پیگیری `VPN-XXXXXX` صادر می‌شود.
3. در صفحه‌ی موفقیت، دکمه‌ی **«باز کردن ربات و ارسال رسید پرداخت»** به `https://t.me/<bot_username>?start=pay_<CODE>` می‌رود ← ربات کد را می‌شناسد، شماره کارت و مبلغ را نشان می‌دهد و منتظر عکس/فایل/متن رسید می‌ماند.
4. ربات رسید را با کپشن کامل و دکمه‌های `✅ تایید و صدور اشتراک` / `❌ رد` برای مدیر (`ADMIN_TELEGRAM_ID`) می‌فرستد.
5. مدیر تایید می‌کند (در ربات یا در تب «پنل ادمین» مینی‌اپ) ← `status='approved'`، تاریخ انقضا و لینک‌های Sub/VLESS ساخته می‌شوند و **ربات لینک‌ها را در تلگرام برای مشتری می‌فرستد**.
6. کاربر در تب **«اشتراک من»** (که سفارش‌های حساب تلگرامش را خودکار نشان می‌دهد) حجم/روز باقی‌مانده و لینک‌ها را می‌بیند و می‌تواند **تمدید یک‌کلیک** بزند (که سفارش جدید pending می‌سازد و چرخه‌ی رسید تکرار می‌شود).

---

## 🌐 اتصال به Marzban / 3x-ui

خروجی پیش‌فرض لینک‌های نمونه‌ی قطعی است:
- Sub: `<panel_api_url یا https://sub.vpnbrutal.ir>/sub/<tracking_code>`
- VLESS: `vless://<uuid>@<host>:443?...&flow=xtls-rprx-vision#VPN-BRUTAL-<tracking_code>`

برای اتصال واقعی به **Marzban**:
1. در مینی‌اپ: **پنل ادمین ← تنظیمات ← اتصال به Marzban / 3x-ui** آدرس API را بگذارید، مثلاً `https://panel.example.com:8000`.
2. در `.env`: `MARZBAN_USERNAME` و `MARZBAN_PASSWORD`.
3. هنگام تایید سفارش (از ربات یا مینی‌اپ)، `provision_subscription()` با `POST /api/admin/token` توکن می‌گیرد و با `POST /api/user` کاربر VLESS Reality با `expire` و `data_limit` برابر سفارش می‌سازد؛ در صورت هر خطا بی‌صدا به لینک‌های نمونه برمی‌گردد.

برای **3x-ui** یا هر پنل دیگر، کافی است تابع `provision_subscription()` در `server.py` و `bot.py` را با API آن پنل هماهنگ کنید؛ بقیه‌ی جریان بدون تغییر کار می‌کند.

---

## 🗄 ساختار دیتابیس (`vpn_panel.db`)

همان جدول‌های قبلی، مشترک بین `server.py` و `bot.py`:

- **`settings`** (`key`, `value`) — `price_per_gb`, `price_per_day`, `device_fee`, `card_number`, `card_holder`, `bot_token`, `panel_api_url`, `admin_pin`, `bot_username`, `admin_telegram_id`
- **`plans`** (`id`, `slug`, `name`, `tagline`, `days`, `gb`, `devices`, `location`, `protocol`, `price_toman`, `badge`, `accent`, `active`)
- **`coupons`** (`code`, `percent`, `active`, `created_at`)
- **`users`** (`id`, `username`, `telegram_id`, `phone`, `contact`, `status`, `created_at`)
- **`orders`** (`id`, `tracking_code`, `source`, `user_id`, `user_contact`, `plan_id`, `plan_name`, `days`, `gb`, `devices`, `location`, `protocol`, `price_toman`, `coupon_code`, `status`, `sub_link`, `vless_link`, `created_at`, `expires_at`, `used_gb`)

وضعیت‌ها: سفارش `pending` / `approved` / `rejected`؛ کاربر `active` / `suspended` / `expired`؛ `source`: `web` یا `telegram`.

---

## 🔐 نکات امنیتی

- `BOT_TOKEN` و `ADMIN_TELEGRAM_ID` را فقط در `.env` (یا متغیرهای محیطی سرویس) نگه دارید و `.env` را در گیت نگذارید.
- تایید `initData` با HMAC-SHA256 انجام می‌شود و `auth_date` قدیمی‌تر از `INIT_DATA_MAX_AGE` ثانیه (پیش‌فرض ۲۴ ساعت) رد می‌شود. هویت کاربر از `initData` تاییدشده خوانده می‌شود، نه از بدنه‌ی درخواست.
- مدیر تلگرامی فقط وقتی بدون پین وارد می‌شود که `initData` معتبر و `user.id` در `ADMIN_TELEGRAM_ID` (یا تنظیمات) باشد.
- پین پیش‌فرض پنل `1234` است؛ از **پنل ادمین ← تنظیمات ← امنیت** عوضش کنید.
- چون سرور مینی‌اپ روی اینترنت است، حتماً پین قوی بگذارید و در صورت امکان `VPN_SEED_DEMO=0` را برای استقرار واقعی فعال کنید.
- هر کس کد پیگیری یا آیدی/شماره‌ی یک کاربر را داشته باشد می‌تواند در «پیگیری اشتراک» وضعیت و لینک‌های آن را ببیند؛ برای محیط واقعی می‌توانید در `api_lookup` تایید اضافه (مثلاً تطبیق با `telegram_id` کاربر) بگذارید.

---

## 🛠 عیب‌یابی

| مشکل | راه‌حل |
|---|---|
| دکمه «🚀 باز کردن مینی‌اپ فروشگاه» در ربات نیست | `WEBAPP_URL` را در `.env` بگذارید (باید با `https://` شروع شود، بدون `/` انتهایی) و ربات را ری‌استارت کنید. با `/app` هم چک کنید. |
| تلگرام می‌گوید Web App URL نامعتبر است | آدرس باید HTTPS معتبر با گواهی معتبر باشد؛ `http://`، IP خام یا self-signed قبول نیست. |
| مینی‌اپ باز می‌شود ولی «ارتباط با سرور برقرار نشد» | مطمئن شوید سرور روی همان دامنه‌ی `WEBAPP_URL` در دسترس است (`GET https://دامنه/healthz` باید `{"ok":true,...}` بدهد) و reverse proxy مسیر `/api/*` را هم پاس می‌دهد. |
| پنل ادمین خودکار باز نمی‌شود | `ADMIN_TELEGRAM_ID` باید دقیقاً آیدی عددی حساب تلگرامی باشد که مینی‌اپ را باز کرده (با `/id` در ربات ببینید) و `BOT_TOKEN` سرور همان توکن ربات باشد. |
| `unauthorized` یا پین اشتباه | پین پیش‌فرض `1234` است؛ اگر عوضش کرده‌اید همان را بزنید. |
| `BOT_TOKEN تنظیم نشده است` | `.env` را کنار `run.py` بگذارید یا متغیر محیطی `BOT_TOKEN` را ست کنید. |
| `409 Conflict` | دو نسخه از ربات با یک توکن اجراست؛ یکی را ببندید (مثلاً `RUN_MODE=web` روی سرویس دوم). |
| رسید به مدیر نمی‌رسد | `ADMIN_TELEGRAM_ID` را ست کنید (یا در تنظیمات پنل «آیدی عددی تلگرام مدیر» را پر کنید) و با `/pending` چک کنید. |
| داده‌های مینی‌اپ و ربات یکی نیست | `VPN_DB_PATH` هر دو باید به یک فایل اشاره کند (پیش‌فرض: `vpn_panel.db` کنار کد). |
| ربات روی Render/Railway بعد از مدتی آفلاین می‌شود | پلن رایگان سرویس را می‌خواباند؛ پلن همیشه‌روشن بگیرید یا ربات را روی VPS جدا اجرا کنید. |

---

## 🧪 تست‌های انجام‌شده (خلاصه)

- `server.py`: سرو `/` (HTML مینی‌اپ)، `/healthz`، `/api/load`، تایید `initData` معتبر/نامعتبر/منقضی، ثبت سفارش با `telegram_id` و `initData`، `/api/lookup` با کد/آیدی/شناسه‌ی عددی، همه‌ی `/api/admin/*` با پین و با `initData` مدیر.
- `webapp/index.html`: پارس شدن جاوااسکریپت با Esprima، اجرای واقعی DOM/API در مرورگر بدون تلگرام و با `Telegram.WebApp` شبیه‌سازی‌شده (تست یکپارچه با `server.py`).
- `bot.py`: ساخت دکمه `WebAppInfo` با `WEBAPP_URL`، `set_chat_menu_button`، جریان رسید و تایید/رد، و دیتابیس مشترک با `server.py`.

ساخته‌شده برای **VPN BRUTAL** — Neo-Brutalist VPN Sales Panel، این بار به‌صورت **Telegram Mini App** 🛡️
