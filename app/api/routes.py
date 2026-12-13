"""HTTP routes for the stock research API."""

from __future__ import annotations

import time
from typing import Any

from flask import Blueprint, current_app, jsonify, render_template, request

from ..application.agent import StockAgent
from ..config import Settings
from ..infrastructure.database import AnalysisStore
from ..infrastructure.llm import LLMAnalyzer
from ..infrastructure.market import MockDataProvider, YFinanceProvider
from ..infrastructure.news import build_news_source
from .errors import ApiError, ErrorCode, request_id
from .schemas import parse_analyze_payload

bp = Blueprint("api", __name__)


def get_settings() -> Settings:
    """Explicit settings win; otherwise read the environment on every request."""
    configured = current_app.config.get("SETTINGS")
    if isinstance(configured, Settings):
        return configured
    return Settings.from_env()


def get_store(settings: Settings) -> AnalysisStore:
    """One store per database path so the DDL runs once, not per request."""
    stores: dict[str, AnalysisStore] = current_app.extensions.setdefault("stock_stores", {})
    store = stores.get(settings.database_path)
    if store is None:
        store = AnalysisStore(settings.database_path)
        stores[settings.database_path] = store
    return store


def build_agent(settings: Settings, api_key: str = "") -> StockAgent:
    """Composition root for one request; the API key is never stored."""
    provider = MockDataProvider() if settings.provider == "mock" else YFinanceProvider()
    request_key = api_key.strip()
    return StockAgent(
        provider=provider,
        store=get_store(settings),
        # A request key enables LLM use even when the deployment keeps USE_LLM=false.
        # Passing an explicit empty string prevents accidental environment-key fallback.
        llm=LLMAnalyzer(
            model=settings.llm_model,
            enabled=settings.use_llm or bool(request_key),
            api_key=request_key,
            timeout=settings.llm_timeout,
            reasoning_effort=settings.llm_reasoning_effort,
        ),
        news_limit=settings.news_limit,
        news_source=build_news_source(provider, fallback=settings.news_fallback),
    )


@bp.get("/")
def index() -> Any:
    return render_template("index.html")


@bp.get("/healthz")
@bp.get("/health")
def healthz() -> Any:
    """Liveness probe.

    `/healthz` is the path render.yaml and DEPLOY_RENDER.md tell the platform
    to check; `/health` stays as an alias for monitors configured earlier.
    Both return the same body.
    """
    return jsonify({"status": "ok", "request_id": request_id()})


@bp.post("/analyze")
def analyze() -> Any:
    started = time.monotonic()
    settings = get_settings()
    payload = parse_analyze_payload(request.get_json(silent=True) or {}, settings)

    try:
        result = build_agent(settings, api_key=payload.api_key).analyze(payload.request)
    except Exception as exc:
        raise ApiError(
            ErrorCode.ANALYSIS_FAILED,
            "analysis failed; check the service logs",
            500,
        ) from exc

    current_app.logger.info(
        "analysis ok symbol=%s analysis_id=%s elapsed=%.1fs request_id=%s",
        payload.request.symbol,
        getattr(result, "analysis_id", None),
        time.monotonic() - started,
        request_id(),
    )
    body = result.to_dict()
    body["request_id"] = request_id()
    return jsonify(body)
