import os
import requests
from dotenv import load_dotenv

load_dotenv()
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
APP_URL = (os.getenv("BASE_URL") or "https://orion-cloud-1.onrender.com").strip().rstrip("/")

if not TELEGRAM_BOT_TOKEN:
    raise SystemExit("[ERROR] TELEGRAM_BOT_TOKEN no configurado en .env")

webhook_target = f"{APP_URL}/webhook/{TELEGRAM_BOT_TOKEN}"
api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/setWebhook"

print(f"[INFO] Registrando Telegram Webhook en: {APP_URL}/webhook/<REDACTED_TOKEN>")
try:
    response = requests.post(api_url, json={"url": webhook_target}, timeout=15)
    print("Response Status Code:", response.status_code)
    print("Response JSON:", response.json())
except Exception as e:
    print("Error:", e)
