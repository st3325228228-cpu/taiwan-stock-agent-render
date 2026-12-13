"""Small HTTP wrapper around the original read-only Taiwan stock agent."""

from __future__ import annotations

import os
import time

from flask import Flask, jsonify, render_template, request

from app.application.agent import StockAgent
from app.config import Settings
from app.domain.models import AnalysisRequest
from app.infrastructure.database import AnalysisStore
from app.infrastructure.llm import LLMAnalyzer
from app.infrastructure.market import MockDataProvider, YFinanceProvider, validate_symbol

app = Flask(__name__)

# One store per database path: the DDL runs once, not on every request.
_stores: dict[str, AnalysisStore] = {}


def get_store(path: str) -> AnalysisStore:
    store = _stores.get(path)
    if store is None:
        store = AnalysisStore(path)
        _stores[path] = store
    return store


def build_agent(api_key: str = "") -> StockAgent:
    settings = Settings.from_env()
    provider = MockDataProvider() if settings.provider == "mock" else YFinanceProvider()
    request_key = api_key.strip()
    return StockAgent(
        provider=provider,
        store=get_store(settings.database_path),
        # A request key enables LLM use even when Render keeps USE_LLM=false.
        # Passing an explicit empty string prevents accidental env-key fallback.
        llm=LLMAnalyzer(
            model=settings.llm_model,
            enabled=settings.use_llm or bool(request_key),
            api_key=request_key,
            timeout=settings.llm_timeout,
            reasoning_effort=settings.llm_reasoning_effort,
        ),
        news_limit=settings.news_limit,
    )


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.post("/analyze")
def analyze():
    started = time.monotonic()
    settings = Settings.from_env()
    payload = request.get_json(silent=True) or {}

    raw_symbol = str(payload.get("symbol", "")).strip()
    if not raw_symbol:
        return jsonify({"error": "symbol is required, for example 2330"}), 400
    try:
        symbol = validate_symbol(raw_symbol)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422

    question = str(
        payload.get(
            "question",
            "請綜合分析這檔股票的價格、技術面、基本面與近期新聞。",
        )
    ).strip()
    if not question:
        return jsonify({"error": "question must not be empty"}), 400
    if len(question) > settings.max_question_chars:
        return (
            jsonify(
                {
                    "error": f"question must be at most {settings.max_question_chars} characters"
                }
            ),
            422,
        )

    request_key = payload.get("openai_api_key", "")
    if request_key is None:
        request_key = ""
    if not isinstance(request_key, str):
        return jsonify({"error": "openai_api_key must be a string"}), 400

    try:
        result = build_agent(api_key=request_key).analyze(
            AnalysisRequest(symbol=symbol, question=question)
        )
    except Exception:
        app.logger.exception("stock analysis failed symbol=%s", symbol)
        return jsonify({"error": "analysis failed; check the service logs"}), 500

    app.logger.info(
        "analysis ok symbol=%s analysis_id=%s elapsed=%.1fs",
        symbol,
        getattr(result, "analysis_id", None),
        time.monotonic() - started,
    )
    return jsonify(result.to_dict())


if __name__ == "__main__":
    port = int(os.getenv("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
