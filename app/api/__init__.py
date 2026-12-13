"""Flask application factory for the stock research API.

Run locally with:

    flask --app app.api:create_app run --port 10000

Production (Render) uses:

    gunicorn --bind 0.0.0.0:$PORT "app.api:create_app()"
"""

from __future__ import annotations

import uuid
from pathlib import Path

from flask import Flask, g, request

from ..config import Settings
from .errors import register_error_handlers
from .routes import bp

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def create_app(settings: Settings | None = None) -> Flask:
    """Build a Flask app; settings=None keeps reading the environment per request."""
    app = Flask(
        __name__,
        template_folder=str(PROJECT_ROOT / "templates"),
        static_folder=str(PROJECT_ROOT / "static"),
    )
    # Flask's default provider keeps ASCII escaping on; Traditional Chinese
    # error messages and reports should stay readable in the JSON body.
    app.json.ensure_ascii = False  # type: ignore[attr-defined]
    app.config["SETTINGS"] = settings
    app.extensions.setdefault("stock_stores", {})

    app.register_blueprint(bp)
    register_error_handlers(app)

    @app.before_request
    def assign_request_id() -> None:
        # Honour an upstream proxy's id so logs can be correlated end to end.
        g.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        g.path = request.path

    @app.after_request
    def add_request_id_header(response):
        response.headers["X-Request-ID"] = getattr(g, "request_id", "")
        return response

    return app


__all__ = ["create_app"]
