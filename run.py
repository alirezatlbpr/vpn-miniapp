#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VPN BRUTAL — Telegram Mini App + Bot launcher.

Runs the Flask web server (``server.py`` serving ``webapp/index.html`` + API)
and the Telegram bot (``bot.py``, long polling) in a single process:

    python run.py

Environment variables (see ``.env.example``):
    BOT_TOKEN            Bot token from @BotFather (required for the bot)
    ADMIN_TELEGRAM_ID    Numeric Telegram id of the admin (receipts + admin login)
    WEBAPP_URL           Public HTTPS URL of this server (Mini App URL)
    PORT                 HTTP port (default 8080; Render/Railway/Liara set it)
    WEBAPP_HOST          Bind address (default 0.0.0.0)
    VPN_DB_PATH          Path to the shared SQLite database file
    RUN_MODE             all (default) | web | bot

``RUN_MODE=web`` runs only the Flask app (useful with gunicorn / a separate bot
process), ``RUN_MODE=bot`` runs only the bot polling loop.
"""

from __future__ import annotations

import logging
import os
import threading
import time

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - python-dotenv is optional at runtime
    pass

import server  # noqa: E402  (load_dotenv must run first)
import bot as bot_module  # noqa: E402

logger = logging.getLogger("vpn-brutal-run")


def start_web(host=None, port=None):
    """Start the Flask app in a background thread with werkzeug's threaded server."""
    from werkzeug.serving import make_server

    host = host or os.environ.get("WEBAPP_HOST", "0.0.0.0")
    port = int(port or os.environ.get("PORT", "8080"))
    httpd = make_server(host, port, server.app, threaded=True)
    thread = threading.Thread(target=httpd.serve_forever, name="webapp-http", daemon=True)
    thread.start()
    logger.info("WebApp server listening on http://%s:%s (db=%s)", host, port, server.DB_PATH)
    return httpd


def _serve_until_interrupted(httpd):
    logger.info("VPN BRUTAL Mini App server is running. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            httpd.shutdown()
        except Exception:
            pass
        logger.info("WebApp server stopped.")


def main():
    logging.basicConfig(
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        level=logging.INFO,
    )
    mode = os.environ.get("RUN_MODE", "all").strip().lower() or "all"
    if mode not in ("all", "web", "bot"):
        mode = "all"

    srv = None
    if mode in ("all", "web"):
        srv = start_web()

    if mode in ("all", "bot"):
        if not bot_module.BOT_TOKEN:
            logger.error(
                "BOT_TOKEN تنظیم نشده است؛ ربات اجرا نشد. "
                "توکن را از @BotFather بگیر و در .env بگذار (برای اجرای فقط وب: RUN_MODE=web)."
            )
            if srv is None:
                raise SystemExit(1)
        else:
            bot_module.init_db()
            if not bot_module.webapp_enabled():
                logger.warning(
                    "WEBAPP_URL تنظیم نشده یا https نیست؛ دکمه مینی‌اپ در ربات نمایش داده نمی‌شود."
                )
            application = bot_module.build_application()
            logger.info(
                "VPN BRUTAL bot is starting (polling)%s…",
                " alongside the Mini App server" if mode == "all" else "",
            )
            bot_stopped_normally = False
            try:
                application.run_polling(allowed_updates=bot_module.Update.ALL_TYPES)
                bot_stopped_normally = True
            except Exception as exc:  # e.g. InvalidToken / network/bootstrap errors
                logger.error("Bot polling failed: %s", exc)
            if mode == "bot":
                raise SystemExit(0 if bot_stopped_normally else 1)
            if bot_stopped_normally:
                # Bot was stopped normally (Ctrl+C): shut the web server down too.
                if srv is not None:
                    try:
                        srv.shutdown()
                    except Exception:
                        pass
                return
            logger.warning(
                "Bot stopped with an error; the Mini App web server keeps running "
                "(fix BOT_TOKEN / network and restart)."
            )

    if srv is not None:
        _serve_until_interrupted(srv)


if __name__ == "__main__":
    main()
