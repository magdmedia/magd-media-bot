"""Webhook entrypoint so the bot can run as a Render web service (free plan friendly)."""
import os

import database
from bot import build_application


def main():
    database.init_db()
    application = build_application()

    port = int(os.environ.get("PORT", "10000"))
    path = os.environ.get("WEBHOOK_PATH", "telegram")
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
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
