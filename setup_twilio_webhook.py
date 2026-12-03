import os
from twilio.rest import Client
from dotenv import load_dotenv

load_dotenv()
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
BASE_URL = (os.getenv("BASE_URL") or "https://orion-cloud-1.onrender.com").strip().rstrip("/")

print("Buscando telefonos en la cuenta de Twilio...")
try:
    client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    numbers = client.incoming_phone_numbers.list()

    if not numbers:
        print("No se encontraron numeros en la cuenta.")

    for record in numbers:
        print(f"Numero: {record.phone_number}, SID: {record.sid}")
        client.incoming_phone_numbers(record.sid).update(
            voice_url=f"{BASE_URL}/incoming-call",
            voice_method="POST",
            status_callback=f"{BASE_URL}/voice/call-status",
            status_callback_method="POST",
            sms_url=f"{BASE_URL}/webhook/twilio_whatsapp",
            sms_method="POST",
        )
        print(f"[OK] Webhooks (Voz, StatusCallback y SMS/WhatsApp) actualizados en {record.phone_number}")

except Exception as e:
    print(f"Error conectando a Twilio: {e}")
