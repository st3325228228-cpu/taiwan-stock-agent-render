"""WSGI entry point kept for older deployment settings.

New deployments should use ``gunicorn "app.api:create_app()"`` or
``flask --app app.api:create_app run``; this module stays as a thin shim so
existing Render services that point at ``web:app`` keep working.
"""

from __future__ import annotations

from app.api import create_app

app = create_app()

if __name__ == "__main__":
    import os

    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")))
