import os
import requests
from dotenv import load_dotenv

load_dotenv()
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
TELEGRAM_WEBHOOK_SECRET = (os.getenv("TELEGRAM_WEBHOOK_SECRET") or "").strip()
APP_URL = (os.getenv("BASE_URL") or "https://orion-cloud-1.onrender.com").strip().rstrip("/")

if not TELEGRAM_BOT_TOKEN:
    raise SystemExit("[ERROR] TELEGRAM_BOT_TOKEN no configurado en .env")

webhook_target = f"{APP_URL}/telegram/webhook"
api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/setWebhook"
payload = {"url": webhook_target, "drop_pending_updates": False}
if TELEGRAM_WEBHOOK_SECRET:
    payload["secret_token"] = TELEGRAM_WEBHOOK_SECRET

print(f"[INFO] Registrando Telegram Webhook en: {webhook_target} (secret_token={'SI' if TELEGRAM_WEBHOOK_SECRET else 'NO'})")
try:
    response = requests.post(api_url, json=payload, timeout=15)
    print("Response Status Code:", response.status_code)
    print("Response JSON:", response.json())
except Exception as e:
    print("Error:", e)
