from types import SimpleNamespace

import pandas as pd
import pytest

from app.application.agent import StockAgent
from app.application.tools import PriceTool
from app.domain.models import AnalysisBundle, AnalysisRequest
from app.infrastructure.database import AnalysisStore
from app.infrastructure.llm import LLMAnalyzer
from app.infrastructure.market import MockDataProvider, YFinanceProvider, validate_symbol


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Open": [100.0, 101.0],
            "High": [101.0, 102.0],
            "Low": [99.0, 100.0],
            "Close": [100.5, 101.5],
            "Volume": [1000, 1100],
        },
        index=pd.to_datetime(["2024-01-01", "2024-01-02"]),
    )


class FakeYahoo:
    """Listed symbols return data; 6488 only exists on the OTC (.TWO) namespace."""

    def __init__(self) -> None:
        self.requested: list[str] = []

    def Ticker(self, symbol: str):
        self.requested.append(symbol)

        class Ticker:
            def history(self, **kwargs):
                if symbol.startswith("6488") and symbol.endswith(".TW"):
                    return pd.DataFrame()
                return _frame()

        return Ticker()


def _provider(fake: FakeYahoo) -> YFinanceProvider:
    provider = YFinanceProvider.__new__(YFinanceProvider)
    provider._yf = fake
    provider._resolved = {}
    return provider


def test_otc_code_falls_back_to_two_namespace():
    fake = FakeYahoo()
    provider = _provider(fake)

    frame = provider.fetch_history("6488")

    assert len(frame) == 2
    assert fake.requested[:2] == ["6488.TW", "6488.TWO"]
    assert provider.resolve("6488") == "6488.TWO"


def test_listed_code_does_not_probe_otc_namespace():
    fake = FakeYahoo()
    provider = _provider(fake)

    provider.fetch_history("2330")

    assert fake.requested == ["2330.TW"]
    assert provider.resolve("2330") == "2330.TW"


def test_unknown_symbol_reports_both_namespaces():
    class EmptyYahoo(FakeYahoo):
        def Ticker(self, symbol: str):
            self.requested.append(symbol)

            class Ticker:
                def history(self, **kwargs):
                    return pd.DataFrame()

            return Ticker()

    with pytest.raises(ValueError, match=r"\.TWO"):
        _provider(EmptyYahoo()).fetch_history("9999")


@pytest.mark.parametrize("symbol", ["<script>", "2330; rm -rf /", "", "2330.TWX"])
def test_invalid_symbols_are_rejected(symbol):
    with pytest.raises(ValueError):
        validate_symbol(symbol)


def test_price_tool_fetches_history_once():
    class CountingProvider(MockDataProvider):
        calls = 0

        def fetch_history(self, symbol, period="2y"):
            CountingProvider.calls += 1
            return super().fetch_history(symbol, period)

    provider = CountingProvider()
    result, history = PriceTool(provider).run("2330")

    assert CountingProvider.calls == 1
    assert result.data["symbol"] == "2330.TW"
    assert not history.empty


def test_history_context_is_not_loaded_unless_requested(tmp_path):
    store = AnalysisStore(str(tmp_path / "agent.db"))
    agent = StockAgent(MockDataProvider(), store, LLMAnalyzer(enabled=False))
    agent.analyze(AnalysisRequest(symbol="2330", question="請綜合分析"))

    skipped = agent.analyze(AnalysisRequest(symbol="2330", question="只看股價"))
    assert skipped.bundle.sections["database"]["data"]["recent_analyses"] == []
    assert skipped.bundle.sections["database"]["data"]["history_requested"] is False

    asked = agent.analyze(AnalysisRequest(symbol="2330", question="和上次分析比較"))
    recent = asked.bundle.sections["database"]["data"]["recent_analyses"]
    assert recent and recent[0]["report_excerpt"]
    assert "report" not in recent[0]


def test_lookback_selects_history_period():
    agent = StockAgent(MockDataProvider(), AnalysisStore(":memory:"), LLMAnalyzer(enabled=False))
    assert agent._period_for(120) == "6mo"
    assert agent._period_for(365) == "1y"
    assert agent._period_for(730) == "2y"
    assert agent._period_for(2000) == "5y"


class _Completions:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if "extra_body" in kwargs:
            raise TypeError("unexpected keyword argument 'extra_body'")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="報告內容"))]
        )


def test_llm_retries_without_reasoning_fields():
    completions = _Completions()
    analyzer = LLMAnalyzer(api_key="test-key")
    analyzer._client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

    report = analyzer.generate(AnalysisBundle(symbol="2330.TW", question="分析"))

    assert report == "報告內容"
    assert analyzer.last_error is None
    assert len(completions.calls) == 2
    assert "max_tokens" in completions.calls[1]
    assert completions.calls[0]["timeout"] == analyzer.timeout


def test_llm_falls_back_when_every_attempt_fails():
    class Broken:
        def create(self, **kwargs):
            raise RuntimeError("provider down")

    analyzer = LLMAnalyzer(api_key="test-key")
    analyzer._client = SimpleNamespace(chat=SimpleNamespace(completions=Broken()))

    report = analyzer.generate(AnalysisBundle(symbol="2330.TW", question="分析"))

    assert "Important Notice" in report
    assert "provider down" in (analyzer.last_error or "")


def test_web_rejects_bad_symbol_and_long_question(monkeypatch, tmp_path):
    monkeypatch.setenv("STOCK_DATA_PROVIDER", "mock")
    monkeypatch.setenv("USE_LLM", "false")
    monkeypatch.setenv("STOCK_AGENT_DB", str(tmp_path / "agent.db"))
    from app.api import create_app

    client = create_app().test_client()

    assert client.post("/analyze", json={"symbol": "<script>"}).status_code == 422
    assert (
        client.post(
            "/analyze", json={"symbol": "2330", "question": "x" * 501}
        ).status_code
        == 422
    )
