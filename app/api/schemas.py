"""Request parsing and validation for the HTTP API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..config import Settings
from ..domain.models import AnalysisRequest
from ..domain.symbols import validate_symbol
from .errors import ApiError, ErrorCode

DEFAULT_QUESTION = "請綜合分析這檔股票的價格、技術面、基本面與近期新聞。"


@dataclass(frozen=True)
class AnalyzePayload:
    """Validated input for one analysis request."""

    request: AnalysisRequest
    api_key: str = ""


def parse_analyze_payload(payload: Any, settings: Settings) -> AnalyzePayload:
    """Validate the JSON body or raise ApiError with a stable code."""
    if not isinstance(payload, dict):
        raise ApiError(ErrorCode.INVALID_PAYLOAD, "請求內容必須是 JSON 物件", 400)

    raw_symbol = str(payload.get("symbol", "")).strip()
    if not raw_symbol:
        raise ApiError(
            ErrorCode.MISSING_SYMBOL, "symbol is required, for example 2330", 400
        )
    try:
        symbol = validate_symbol(raw_symbol)
    except ValueError as exc:
        raise ApiError(ErrorCode.INVALID_SYMBOL, str(exc), 422) from exc

    question = str(payload.get("question", DEFAULT_QUESTION)).strip()
    if not question:
        raise ApiError(ErrorCode.MISSING_QUESTION, "question must not be empty", 400)
    if len(question) > settings.max_question_chars:
        raise ApiError(
            ErrorCode.INVALID_QUESTION,
            f"question must be at most {settings.max_question_chars} characters",
            422,
        )

    api_key = payload.get("openai_api_key", "")
    if api_key is None:
        api_key = ""
    if not isinstance(api_key, str):
        raise ApiError(ErrorCode.INVALID_API_KEY, "openai_api_key must be a string", 400)
    if len(api_key) > settings.max_api_key_chars:
        raise ApiError(ErrorCode.INVALID_API_KEY, "openai_api_key is too long", 422)

    return AnalyzePayload(
        request=AnalysisRequest(symbol=symbol, question=question),
        api_key=api_key.strip(),
    )
