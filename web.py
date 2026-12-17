"""Webhook entrypoint: runs the bot as an HTTP web service (Hugging Face Spaces / Render)."""
import os

import database
from bot import build_application


def public_base_url():
    for key in ("PUBLIC_URL", "RENDER_EXTERNAL_URL"):
        value = os.environ.get(key, "").rstrip("/")
        if value:
            return value
    space_host = os.environ.get("SPACE_HOST", "").strip()
    if space_host:
        return "https://" + space_host
    return ""


def main():
    database.init_db()
    application = build_application()

    port = int(os.environ.get("PORT", "7860"))
    path = os.environ.get("WEBHOOK_PATH", "telegram")
    base = public_base_url()
    webhook_url = f"{base}/{path}" if base else None

    application.run_webhook(
        listen="0.0.0.0",
        port=port,
        url_path=path,
        webhook_url=webhook_url,
        drop_pending_updates=True,
        allowed_updates=["message", "callback_query"],
    )


if __name__ == "__main__":
    main()
