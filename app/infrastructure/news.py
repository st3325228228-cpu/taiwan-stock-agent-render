"""News sources with a fallback chain.

Yahoo's per-symbol news endpoint is the primary source, but it is frequently
rate limited from data-centre IPs (see docs/baseline.md). The chain therefore
degrades to official TWSE announcements and then to a market-level RSS feed,
recording every attempt so the report can explain what it used.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Protocol

import requests

from ..domain.models import ToolResult, now_utc_iso

DEFAULT_TIMEOUT = (3.05, 8.0)

TWSE_DIVIDEND_URL = "https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL"
TWSE_NEWS_URL = "https://openapi.twse.com.tw/v1/news/newsList"
TWSE_MARKET_RSS_URL = "https://tw.stock.yahoo.com/rss?category=tw-market"

USER_AGENT = "taiwan-stock-agent/0.1 (+https://github.com/st3325228228-cpu/taiwan-stock-agent-render)"


class NewsSource(Protocol):
    """One place news can come from."""

    name: str

    def fetch(self, symbol: str, limit: int = 8) -> ToolResult:
        ...


def _roc_date_to_iso(value: str) -> str | None:
    """Convert TWSE's ROC date (1151210 = 2026-12-10) to an ISO timestamp."""
    digits = "".join(ch for ch in str(value) if ch.isdigit())
    if len(digits) != 7:
        return None
    try:
        year = int(digits[:3]) + 1911
        return datetime(year, int(digits[3:5]), int(digits[5:7]), tzinfo=timezone.utc).isoformat()
    except ValueError:
        return None


def _dedupe(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for item in sorted(items, key=lambda x: x.get("published_at") or "", reverse=True):
        key = (item.get("title") or item.get("link") or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(item)
        if len(unique) >= limit:
            break
    return unique


class ProviderNewsSource:
    """Primary source: whatever `fetch_news` the market data provider offers."""

    def __init__(self, provider: Any) -> None:
        self.provider = provider
        self.name = f"{getattr(provider, 'name', 'provider')} 新聞"

    def fetch(self, symbol: str, limit: int = 8) -> ToolResult:
        return self.provider.fetch_news(symbol, limit=limit)


class TwseNewsSource:
    """Official TWSE data: dividend/rights events and exchange news for the symbol."""

    name = "TWSE 公開資訊"

    def __init__(self, session: requests.Session | None = None, timeout: tuple[float, float] = DEFAULT_TIMEOUT):
        self.session = session or requests.Session()
        self.timeout = timeout

    def _get_json(self, url: str) -> list[dict[str, Any]]:
        response = self.session.get(
            url, timeout=self.timeout, headers={"User-Agent": USER_AGENT}
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError(f"unexpected payload from {url}")
        return [row for row in payload if isinstance(row, dict)]

    def fetch(self, symbol: str, limit: int = 8) -> ToolResult:
        code = symbol.split(".")[0]
        items: list[dict[str, Any]] = []
        errors: list[str] = []

        try:
            dividends = self._get_json(TWSE_DIVIDEND_URL)
        except Exception as exc:  # a partial source must not hide the other one
            dividends = []
            errors.append(f"除權息: {type(exc).__name__}")
        company = next((row.get("Name") for row in dividends if row.get("Code") == code), None)
        for row in dividends:
            if row.get("Code") != code:
                continue
            kind = row.get("Exdividend") or "公告"
            detail = row.get("CashDividend") or row.get("StockDividendRatio") or ""
            items.append(
                {
                    "title": f"{row.get('Name', code)}（{code}）{kind}公告：現金股利 {detail}".rstrip("："),
                    "publisher": "臺灣證券交易所",
                    "published_at": _roc_date_to_iso(row.get("Date", "")),
                    "link": "https://www.twse.com.tw/zh/listed/listed/dividend.html",
                    "summary": "交易所除權息公告，數字以公司公告為準。",
                    "scope": "symbol",
                }
            )

        try:
            news = self._get_json(TWSE_NEWS_URL)
        except Exception as exc:
            news = []
            errors.append(f"交易所消息: {type(exc).__name__}")
        for row in news:
            title = str(row.get("Title", ""))
            if code not in title and not (company and company in title):
                continue
            items.append(
                {
                    "title": title,
                    "publisher": "臺灣證券交易所",
                    "published_at": _roc_date_to_iso(row.get("Date", "")),
                    "link": row.get("Url"),
                    "summary": None,
                    "scope": "symbol",
                }
            )

        unique = _dedupe(items, limit)
        status = "ok" if unique else "empty"
        return ToolResult(
            tool="news",
            status=status,
            data={
                "symbol": symbol,
                "company": company,
                "items": unique,
                "partial_errors": errors,
            },
            source=self.name,
            data_as_of=now_utc_iso(),
            error=None if unique else "TWSE 目前沒有這檔股票的新聞或公告",
        )


class RssNewsSource:
    """Generic RSS source; used for market-level news when symbol sources fail."""

    def __init__(
        self,
        url: str = TWSE_MARKET_RSS_URL,
        name: str = "Yahoo 台灣股市 RSS（市場層級）",
        session: requests.Session | None = None,
        timeout: tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> None:
        self.url = url
        self.name = name
        self.session = session or requests.Session()
        self.timeout = timeout

    def fetch(self, symbol: str, limit: int = 8) -> ToolResult:
        response = self.session.get(
            self.url, timeout=self.timeout, headers={"User-Agent": USER_AGENT}
        )
        response.raise_for_status()
        root = ET.fromstring(response.content)
        items: list[dict[str, Any]] = []
        for node in root.iterfind(".//item"):
            published = node.findtext("pubDate")
            try:
                published_at = parsedate_to_datetime(published).isoformat() if published else None
            except (TypeError, ValueError):
                published_at = None
            items.append(
                {
                    "title": (node.findtext("title") or "").strip(),
                    "publisher": (node.findtext("source") or "Yahoo 奇摩股市").strip(),
                    "published_at": published_at,
                    "link": node.findtext("link"),
                    "summary": None,
                    "scope": "market",
                }
            )
        unique = _dedupe(items, limit)
        return ToolResult(
            tool="news",
            status="ok" if unique else "empty",
            data={"symbol": symbol, "items": unique},
            source=self.name,
            data_as_of=now_utc_iso(),
            error=None if unique else "RSS 沒有可用的新聞",
        )


class FallbackNewsSource:
    """Try each source in order and return the first non-empty result."""

    def __init__(self, sources: list[NewsSource]) -> None:
        if not sources:
            raise ValueError("fallback chain needs at least one source")
        self.sources = sources
        self.name = " → ".join(source.name for source in sources)

    def fetch(self, symbol: str, limit: int = 8) -> ToolResult:
        attempts: list[dict[str, Any]] = []
        for index, source in enumerate(self.sources, start=1):
            try:
                result = source.fetch(symbol, limit)
            except Exception as exc:
                attempts.append(
                    {"source": source.name, "status": "error", "error": f"{type(exc).__name__}: {exc}"}
                )
                continue
            items = result.data.get("items") or []
            attempts.append(
                {"source": source.name, "status": result.status, "items": len(items)}
            )
            if result.status == "ok" and items:
                result.data["attempts"] = attempts
                result.data["fallback_used"] = index > 1
                result.data["scope"] = (
                    items[0].get("scope", "symbol") if isinstance(items[0], dict) else "symbol"
                )
                if index > 1:
                    result.source = f"{source.name}（fallback 第 {index} 層）"
                return result

        return ToolResult(
            tool="news",
            status="failed",
            data={"symbol": symbol, "items": [], "attempts": attempts},
            source="fallback chain",
            error="所有新聞來源都失敗或沒有資料",
        )


def build_news_source(provider: Any, fallback: bool = True) -> NewsSource:
    """Compose the chain; Mock providers stay offline and never hit the network."""
    primary = ProviderNewsSource(provider)
    if not fallback or type(provider).__name__ == "MockDataProvider":
        return primary
    return FallbackNewsSource(
        [primary, TwseNewsSource(), RssNewsSource()]
    )
