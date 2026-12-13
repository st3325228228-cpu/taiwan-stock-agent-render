from pathlib import Path

from app.application.agent import StockAgent
from app.domain.models import AnalysisRequest, ToolResult
from app.infrastructure.database import AnalysisStore
from app.infrastructure.llm import LLMAnalyzer
from app.infrastructure.market import MockDataProvider
from app.infrastructure.news import (
    FallbackNewsSource,
    ProviderNewsSource,
    RssNewsSource,
    TwseNewsSource,
    _roc_date_to_iso,
    build_news_source,
)

RSS_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel>
<item><title>\\u53f0\\u80a1\\u6536\\u9ad8</title><link>https://example.com/1</link>
<pubDate>Sat, 12 Dec 2026 08:00:00 +0800</pubDate><source>Yahoo</source></item>
<item><title>\\u5916\\u8cc7\\u8cb7\\u8d85</title><link>https://example.com/2</link>
<pubDate>Fri, 11 Dec 2026 08:00:00 +0800</pubDate><source>Yahoo</source></item>
</channel></rss>"""

DIVIDENDS = [
    {"Date": "1151210", "Code": "2330", "Name": "台積電", "Exdividend": "息", "CashDividend": "7.0"},
    {"Date": "1151211", "Code": "2317", "Name": "鴻海", "Exdividend": "息", "CashDividend": "5.0"},
]
EXCHANGE_NEWS = [
    {"Title": "台積電(2330)法說會摘要", "Url": "https://twse/1", "Date": "1151211"},
    {"Title": "上市公司總市值回升", "Url": "https://twse/2", "Date": "1151211"},
]


class FakeResponse:
    def __init__(self, payload=None, content: bytes = b"", status: int = 200):
        self._payload = payload
        self.content = content
        self.status_code = status

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, timeout=None, headers=None):
        self.calls.append(url)
        for fragment, response in self.routes.items():
            if fragment in url:
                if isinstance(response, Exception):
                    raise response
                return response
        raise AssertionError(f"unexpected url {url}")


def test_roc_date_conversion():
    assert _roc_date_to_iso("1151210").startswith("2026-12-10")
    assert _roc_date_to_iso("") is None
    assert _roc_date_to_iso("abc") is None


def test_twse_source_filters_by_symbol():
    session = FakeSession({
        "TWT48U_ALL": FakeResponse(payload=DIVIDENDS),
        "newsList": FakeResponse(payload=EXCHANGE_NEWS),
    })
    result = TwseNewsSource(session=session).fetch("2330.TW", limit=5)

    assert result.status == "ok"
    assert result.data["company"] == "台積電"
    titles = [item["title"] for item in result.data["items"]]
    assert any("台積電" in title for title in titles)
    assert not any("鴻海" in title or "總市值" in title for title in titles)
    assert all(item["scope"] == "symbol" for item in result.data["items"])


def test_twse_source_survives_one_broken_endpoint():
    session = FakeSession({
        "TWT48U_ALL": RuntimeError("twse down"),
        "newsList": FakeResponse(payload=EXCHANGE_NEWS),
    })
    result = TwseNewsSource(session=session).fetch("2330", limit=5)

    assert result.status == "ok"
    assert result.data["partial_errors"]


def test_rss_source_parses_items():
    session = FakeSession({"rss": FakeResponse(content=RSS_XML)})
    result = RssNewsSource(session=session).fetch("2330", limit=1)

    assert result.status == "ok"
    assert len(result.data["items"]) == 1
    assert result.data["items"][0]["scope"] == "market"
    assert result.data["items"][0]["published_at"].startswith("2026-12-12")


class StubSource:
    def __init__(self, name, result=None, error=None):
        self.name = name
        self.result = result
        self.error = error

    def fetch(self, symbol, limit=8):
        if self.error:
            raise self.error
        return self.result


def _news_result(status="ok", items=None):
    return ToolResult(
        tool="news",
        status=status,
        data={"items": items if items is not None else [{"title": "x", "scope": "symbol"}]},
        source="stub",
    )


def test_fallback_uses_second_source_when_primary_fails():
    chain = FallbackNewsSource([
        StubSource("yahoo", error=RuntimeError("Yahoo is down")),
        StubSource("twse", result=_news_result()),
    ])
    result = chain.fetch("2330", limit=3)

    assert result.status == "ok"
    assert result.data["fallback_used"] is True
    assert len(result.data["attempts"]) == 2
    assert result.data["attempts"][0]["status"] == "error"
    assert "fallback 第 2 層" in result.source


def test_fallback_skips_empty_results():
    chain = FallbackNewsSource([
        StubSource("yahoo", result=_news_result(items=[])),
        StubSource("twse", result=_news_result()),
    ])
    result = chain.fetch("2330", limit=3)

    assert result.status == "ok"
    assert result.data["attempts"][0]["status"] == "ok"
    assert result.data["fallback_used"] is True


def test_fallback_reports_failure_when_every_source_fails():
    chain = FallbackNewsSource([
        StubSource("yahoo", error=RuntimeError("down")),
        StubSource("twse", error=RuntimeError("down")),
        StubSource("rss", result=_news_result(items=[])),
    ])
    result = chain.fetch("2330", limit=3)

    assert result.status == "failed"
    assert len(result.data["attempts"]) == 3
    assert result.data["items"] == []


def test_mock_provider_never_builds_a_network_chain():
    source = build_news_source(MockDataProvider())
    assert isinstance(source, ProviderNewsSource)


def test_real_provider_builds_three_layer_chain():
    class FakeMarketProvider:
        name = "fake market"

        def fetch_news(self, symbol, limit=8):
            return _news_result()

    source = build_news_source(FakeMarketProvider(), fallback=True)
    assert isinstance(source, FallbackNewsSource)
    assert len(source.sources) == 3
    assert source.sources[0].name.startswith("fake market")
    assert source.sources[1].name == "TWSE 公開資訊"
    assert "RSS" in source.sources[2].name


def test_agent_uses_injected_news_source(tmp_path: Path):
    chain = FallbackNewsSource([
        StubSource("yahoo", error=RuntimeError("down")),
        StubSource("twse", result=_news_result()),
    ])
    agent = StockAgent(
        MockDataProvider(),
        AnalysisStore(str(tmp_path / "a.db")),
        LLMAnalyzer(enabled=False),
        news_source=chain,
    )
    response = agent.analyze(AnalysisRequest(symbol="2330", question="請分析新聞"))

    assert response.bundle.sections["news"]["status"] == "ok"
    assert response.bundle.sections["news"]["data"]["fallback_used"] is True
    assert not any("news" in gap for gap in response.bundle.data_gaps)


def test_agent_without_news_source_keeps_provider_behaviour(tmp_path: Path):
    agent = StockAgent(
        MockDataProvider(), AnalysisStore(str(tmp_path / "b.db")), LLMAnalyzer(enabled=False)
    )
    response = agent.analyze(AnalysisRequest(symbol="2330", question="請分析新聞"))

    assert response.bundle.sections["news"]["status"] == "ok"
    assert "attempts" not in response.bundle.sections["news"]["data"]
