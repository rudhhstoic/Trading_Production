"""
app.py — Lightweight Flask server for Angel One SmartAPI callbacks.

Handles:
  GET  /callback   — OAuth redirect URL (receives auth code after login)
  POST /postback   — Order status webhook from Angel One
  GET  /health     — Railway health check
  GET  /token      — View the latest saved access token (for debugging)
"""

import os
import json
import logging
from datetime import datetime
from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# In-memory store (persists while server is running)
# For production, replace with a small SQLite or Redis store
state = {
    "auth_code":    None,
    "access_token": None,
    "orders":       [],
    "last_updated": None,
}


# ── 1. Redirect URL ──────────────────────────────────────────────────────────
# Angel One will redirect here after the user logs in.
# URL format: https://your-app.railway.app/callback?code=AUTH_CODE
@app.route("/callback")
def callback():
    auth_code = request.args.get("code")
    if not auth_code:
        return jsonify({"status": "error", "message": "No auth code received"}), 400

    state["auth_code"]    = auth_code
    state["last_updated"] = datetime.now().isoformat()

    logger.info("Auth code received: %s...", auth_code[:8])

    # Return a clean page — your bot will poll /token to get this code
    return """
    <html><body style="font-family:sans-serif;padding:40px;max-width:500px;margin:auto">
      <h2 style="color:#1a7f4b">✓ Login Successful</h2>
      <p>Your Angel One session has been authorised.</p>
      <p>The trading bot will now collect the token automatically.</p>
      <p style="color:#888;font-size:13px">You can close this tab.</p>
    </body></html>
    """


# ── 2. Postback URL ──────────────────────────────────────────────────────────
# Angel One POSTs order status updates here (filled, rejected, cancelled, etc.)
@app.route("/postback", methods=["POST"])
def postback():
    try:
        data = request.get_json(silent=True) or request.form.to_dict()
        data["received_at"] = datetime.now().isoformat()

        state["orders"].append(data)
        # Keep only last 100 order events in memory
        state["orders"] = state["orders"][-100:]

        logger.info("Order update: %s", json.dumps(data))
        return jsonify({"status": "ok"}), 200

    except Exception as e:
        logger.error("Postback error: %s", e)
        return jsonify({"status": "error", "message": str(e)}), 500


# ── 3. Token endpoint — your bot polls this to get the auth code ──────────────
@app.route("/token")
def get_token():
    # Simple secret key check so only your bot can read this
    secret = request.args.get("secret", "")
    if secret != os.environ.get("CALLBACK_SECRET", "changeme"):
        return jsonify({"status": "unauthorized"}), 401

    return jsonify({
        "auth_code":    state["auth_code"],
        "access_token": state["access_token"],
        "last_updated": state["last_updated"],
    })


# ── 4. Bot calls this to store the access token after exchange ────────────────
@app.route("/store_token", methods=["POST"])
def store_token():
    secret = request.args.get("secret", "")
    if secret != os.environ.get("CALLBACK_SECRET", "changeme"):
        return jsonify({"status": "unauthorized"}), 401

    data = request.get_json()
    state["access_token"] = data.get("access_token")
    state["auth_code"]    = None   # Clear after use
    state["last_updated"] = datetime.now().isoformat()

    return jsonify({"status": "ok"})


# ── 5. Recent orders viewer ────────────────────────────────────────────────────
@app.route("/orders")
def orders():
    secret = request.args.get("secret", "")
    if secret != os.environ.get("CALLBACK_SECRET", "changeme"):
        return jsonify({"status": "unauthorized"}), 401
    return jsonify({"orders": state["orders"]})


# ── 6. Health check for Railway ───────────────────────────────────────────────
@app.route("/health")
def health():
    return jsonify({"status": "ok", "time": datetime.now().isoformat()})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
