"""Error taxonomy and JSON error responses for the HTTP API."""

from __future__ import annotations

from enum import Enum

from flask import Flask, current_app, g, jsonify
from werkzeug.exceptions import HTTPException


class ErrorCode(str, Enum):
    """Stable, machine-readable error codes for API clients."""

    MISSING_SYMBOL = "missing_symbol"
    INVALID_SYMBOL = "invalid_symbol"
    MISSING_QUESTION = "missing_question"
    INVALID_QUESTION = "invalid_question"
    INVALID_API_KEY = "invalid_api_key"
    INVALID_PAYLOAD = "invalid_payload"
    ANALYSIS_FAILED = "analysis_failed"
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    INTERNAL_ERROR = "internal_error"


class ApiError(Exception):
    """Expected client error; rendered as `{error, code, request_id}`."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        status_code: int = 400,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def request_id() -> str:
    """Return the current request id, creating one outside a request context."""
    return getattr(g, "request_id", "unavailable")


def error_response(
    code: ErrorCode, message: str, status_code: int, *, details: dict | None = None
) -> tuple:
    payload: dict[str, object] = {
        "error": message,
        "code": code.value,
        "request_id": request_id(),
    }
    if details:
        payload["details"] = details
    return jsonify(payload), status_code


_HTTP_CODES = {
    400: (ErrorCode.INVALID_PAYLOAD, "請求格式不正確"),
    404: (ErrorCode.NOT_FOUND, "找不到這個路徑"),
    405: (ErrorCode.METHOD_NOT_ALLOWED, "這個路徑不支援此 HTTP 方法"),
    415: (ErrorCode.INVALID_PAYLOAD, "Content-Type 必須是 application/json"),
}


def register_error_handlers(app: Flask) -> None:
    """Render every error as JSON with a stable code and the request id."""

    @app.errorhandler(ApiError)
    def handle_api_error(exc: ApiError):
        app.logger.warning(
            "api error code=%s status=%s path=%s request_id=%s",
            exc.code.value,
            exc.status_code,
            getattr(g, "path", "?"),
            request_id(),
        )
        return error_response(exc.code, exc.message, exc.status_code)

    @app.errorhandler(HTTPException)
    def handle_http_error(exc: HTTPException):
        status = exc.code or 500
        code, message = _HTTP_CODES.get(status, (ErrorCode.INTERNAL_ERROR, exc.name))
        return error_response(code, message, status)

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc: Exception):
        current_app.logger.exception(
            "unhandled error path=%s request_id=%s", getattr(g, "path", "?"), request_id()
        )
        return error_response(ErrorCode.INTERNAL_ERROR, "服務發生未預期的錯誤", 500)
