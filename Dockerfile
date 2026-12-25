# VPN BRUTAL — Telegram Mini App + Bot
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    VPN_DB_PATH=/data/vpn_panel.db

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN mkdir -p /data
VOLUME ["/data"]

EXPOSE 8080

# Runs the Flask Mini App server AND the Telegram bot polling loop in one process.
# (For separate services use RUN_MODE=web with gunicorn, and RUN_MODE=bot for the bot.)
CMD ["python", "run.py"]
