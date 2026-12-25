import os
import requests
from flask import Flask, render_template, request, jsonify, session
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "change-this-before-deploying")
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
MAX_PHOTO_BYTES = 8 * 1024 * 1024

app.config["MAX_CONTENT_LENGTH"] = MAX_PHOTO_BYTES + 1024 * 1024

def telegram_call(method, data=None, files=None):
    if not BOT_TOKEN or not CHAT_ID:
        raise RuntimeError("Telegram is not configured. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.")
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    response = requests.post(url, data=data, files=files, timeout=25)
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError("Telegram API returned an error.")
    return payload

@app.get("/")
def index():
    return render_template("index.html")

@app.post("/api/consent")
def consent():
    body = request.get_json(silent=True) or {}
    if body.get("agree") is not True:
        return jsonify(ok=False, error="Consent is required."), 400
    session["consented"] = True
    return jsonify(ok=True)

@app.post("/api/photo")
def photo():
    if not session.get("consented"):
        return jsonify(ok=False, error="Consent is required first."), 403
    upload = request.files.get("photo")
    if not upload:
        return jsonify(ok=False, error="No photo received."), 400
    image = upload.read(MAX_PHOTO_BYTES + 1)
    if not image or len(image) > MAX_PHOTO_BYTES:
        return jsonify(ok=False, error="Photo is empty or too large."), 413
    caption = "User-approved camera capture from the sharing page."
    try:
        telegram_call(
            "sendPhoto",
            data={"chat_id": CHAT_ID, "caption": caption},
            files={"photo": (secure_filename(upload.filename or "capture.jpg"), image, "image/jpeg")}
        )
        return jsonify(ok=True)
    except Exception:
        app.logger.exception("Telegram photo delivery failed")
        return jsonify(ok=False, error="Could not send photo to Telegram. Check server configuration."), 502

@app.post("/api/location")
def location():
    if not session.get("consented"):
        return jsonify(ok=False, error="Consent is required first."), 403
    body = request.get_json(silent=True) or {}
    try:
        lat = float(body["latitude"])
        lon = float(body["longitude"])
        accuracy = float(body.get("accuracy", 0))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        return jsonify(ok=False, error="Invalid coordinates."), 400

    maps_url = f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"
    message = (
        "User-approved live location update\n"
        f"Latitude: {lat:.6f}\nLongitude: {lon:.6f}\n"
        f"Accuracy: approximately {accuracy:.0f} m\n"
        f"Google Maps: {maps_url}"
    )
    try:
        telegram_call("sendMessage", data={"chat_id": CHAT_ID, "text": message, "disable_web_page_preview": True})
        return jsonify(ok=True, maps_url=maps_url)
    except Exception:
        app.logger.exception("Telegram location delivery failed")
        return jsonify(ok=False, error="Could not send location to Telegram. Check server configuration."), 502

@app.post("/api/device")
def device():
    if not session.get("consented"):
        return jsonify(ok=False, error="Consent is required first."), 403
    body = request.get_json(silent=True) or {}
    # Only browser-provided, non-secret details are sent. No hidden phone-number extraction.
    text = (
        "User-approved device/browser details\n"
        f"Device label (optional): {str(body.get('label', 'Not provided'))[:80]}\n"
        f"Browser/OS user-agent: {str(body.get('userAgent', 'Unavailable'))[:350]}"
    )
    try:
        telegram_call("sendMessage", data={"chat_id": CHAT_ID, "text": text})
        return jsonify(ok=True)
    except Exception:
        app.logger.exception("Telegram device details delivery failed")
        return jsonify(ok=False, error="Could not send details to Telegram."), 502

@app.post("/api/stop")
def stop():
    session.pop("consented", None)
    return jsonify(ok=True)

@app.errorhandler(413)
def too_large(_):
    return jsonify(ok=False, error="Upload too large."), 413

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=False)