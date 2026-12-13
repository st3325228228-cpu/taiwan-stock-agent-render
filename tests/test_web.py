from pathlib import Path

import pytest

from app.api import create_app


@pytest.fixture
def client(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("STOCK_DATA_PROVIDER", "mock")
    monkeypatch.setenv("USE_LLM", "false")
    monkeypatch.setenv("STOCK_AGENT_DB", str(tmp_path / "agent.db"))
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_index_serves_research_ui(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "台股 AI 研究助手" in response.get_data(as_text=True)
    assert "analysis-form" in response.get_data(as_text=True)
    assert "theme-toggle" in response.get_data(as_text=True)
    assert "taiwan-stock-theme" in response.get_data(as_text=True)


def test_analyze_api_still_returns_report(client):
    response = client.post("/analyze", json={"symbol": "2330", "question": "只看股價"})

    assert response.status_code == 200
    body = response.get_json()
    assert body["bundle"]["symbol"] == "2330.TW"
    assert body["bundle"]["sections"]["price"]["status"] == "ok"
    assert "Important Notice" in body["report"]
    assert body["request_id"]


def test_analyze_api_passes_key_only_to_current_request(monkeypatch, client):
    captured = {}

    class FakeResult:
        def to_dict(self):
            return {
                "report": "## Important Notice\nTest report",
                "bundle": {"symbol": "2330.TW", "sections": {}},
                "analysis_id": 7,
            }

    class FakeAgent:
        def analyze(self, request):
            captured["symbol"] = request.symbol
            return FakeResult()

    def fake_build_agent(settings, api_key=""):
        captured["api_key"] = api_key
        return FakeAgent()

    monkeypatch.setattr("app.api.routes.build_agent", fake_build_agent)
    response = client.post(
        "/analyze",
        json={"symbol": "2330", "question": "只看股價", "openai_api_key": "request-only-key"},
    )

    assert response.status_code == 200
    assert captured == {"api_key": "request-only-key", "symbol": "2330"}


@pytest.mark.parametrize("path", ["/healthz", "/health"])
def test_healthz_returns_request_id_header(client, path):
    response = client.get(path, headers={"X-Request-ID": "test-123"})

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "request_id": "test-123"}
    assert response.headers["X-Request-ID"] == "test-123"


def test_errors_always_include_code_and_request_id(client):
    missing = client.post("/analyze", json={})
    assert missing.status_code == 400
    assert missing.get_json()["code"] == "missing_symbol"
    assert missing.get_json()["request_id"] == missing.headers["X-Request-ID"]

    bad = client.post("/analyze", json={"symbol": "<script>"})
    assert bad.status_code == 422
    assert bad.get_json()["code"] == "invalid_symbol"

    long_question = client.post("/analyze", json={"symbol": "2330", "question": "x" * 501})
    assert long_question.status_code == 422
    assert long_question.get_json()["code"] == "invalid_question"

    bad_key = client.post("/analyze", json={"symbol": "2330", "openai_api_key": 123})
    assert bad_key.status_code == 400
    assert bad_key.get_json()["code"] == "invalid_api_key"


def test_unknown_route_and_method_return_json_codes(client):
    not_found = client.get("/nope")
    assert not_found.status_code == 404
    assert not_found.get_json()["code"] == "not_found"

    wrong_method = client.get("/analyze")
    assert wrong_method.status_code == 405
    assert wrong_method.get_json()["code"] == "method_not_allowed"


def test_analysis_failure_returns_500_with_code(monkeypatch, client):
    def boom(settings, api_key=""):
        raise RuntimeError("provider exploded")

    monkeypatch.setattr("app.api.routes.build_agent", boom)
    response = client.post("/analyze", json={"symbol": "2330"})

    assert response.status_code == 500
    body = response.get_json()
    assert body["code"] == "analysis_failed"
    assert "provider exploded" not in body["error"]


def test_factory_builds_independent_apps(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("STOCK_DATA_PROVIDER", "mock")
    monkeypatch.setenv("USE_LLM", "false")
    monkeypatch.setenv("STOCK_AGENT_DB", str(tmp_path / "agent.db"))
    first = create_app()
    second = create_app()

    assert first is not second
    assert first.extensions["stock_stores"] is not second.extensions["stock_stores"]
