import json
from contextlib import suppress
from pathlib import Path

from app.application.agent import StockAgent
from app.domain.models import AnalysisRequest
from app.infrastructure.database import AnalysisStore
from app.infrastructure.llm import LLMAnalyzer
from app.infrastructure.market import MockDataProvider
from bench.instrumentation import CountingLLM, CountingProvider
from bench.run_benchmark import (
    RunRecord,
    benchmark,
    main,
    percentile,
    summarize,
)


def test_counting_provider_counts_every_tool_call():
    provider = CountingProvider(MockDataProvider())
    frame = provider.fetch_history("2330", period="6mo")
    provider.fetch_snapshot("2330", history=frame)
    provider.fetch_fundamentals("2330")
    provider.fetch_news("2330", limit=3)

    snapshot = provider.snapshot()
    assert snapshot["total_calls"] == 4
    assert snapshot["calls"]["fetch_history"] == 1
    assert snapshot["total_failures"] == 0
    assert snapshot["statuses"]["ok"] >= 3


def test_counting_provider_records_failures():
    class Broken(MockDataProvider):
        def fetch_news(self, symbol, limit=8):
            raise RuntimeError("provider down")

    provider = CountingProvider(Broken())
    with suppress(RuntimeError):
        provider.fetch_news("2330")

    assert provider.snapshot()["total_failures"] == 1


def test_counting_llm_estimates_prompt_tokens_without_api_key():
    analyzer = CountingLLM(LLMAnalyzer(enabled=False))
    provider = CountingProvider(MockDataProvider())


    agent = StockAgent(provider, AnalysisStore(":memory:"), analyzer)
    agent.analyze(AnalysisRequest(symbol="2330", question="請綜合分析"))

    snapshot = analyzer.snapshot()
    assert snapshot["calls"] == 1
    assert snapshot["prompt_chars"] > 0
    assert snapshot["prompt_tokens_estimated"] == round(snapshot["prompt_chars"] / 2)
    assert snapshot["usage_tokens"] == 0


def test_percentile_and_summarize():
    assert percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    assert percentile([], 95) == 0.0

    records = [
        RunRecord(1, "ok", 0.1, 4, 0, 1, 1000, 500, 0, 0, 0),
        RunRecord(2, "ok", 0.3, 4, 0, 1, 1000, 500, 0, 1, 1),
        RunRecord(3, "error", 0.2, 0, 1, 0, 0, 0, 0, 0, 0, error="boom"),
    ]
    summary = summarize(records)
    assert summary["runs"] == 3
    assert summary["error_rate"] == round(1 / 3, 4)
    assert summary["provider_calls_mean"] == round(8 / 3, 2)
    assert summary["data_gaps_total"] == 1


def test_benchmark_mock_mode_is_offline_and_complete():
    result = benchmark(
        mode="mock", runs=3, symbol="2330", question="請綜合分析", use_llm=False, warmup=0
    )
    summary = result["summary"]
    assert summary["runs"] == 3
    assert summary["error_rate"] == 0
    assert summary["provider_calls_mean"] == 4
    assert summary["latency_p95_s"] > 0
    assert result["config"]["mode"] == "mock"
    assert len(result["runs"]) == 3
    assert result["runs"][0]["sections"]["price"] == "ok"


def test_cli_writes_json_baseline(tmp_path: Path):
    out = tmp_path / "baseline.json"
    exit_code = main(["--mode", "mock", "--runs", "2", "--warmup", "0", "--out", str(out), "--quiet"])

    assert exit_code == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["summary"]["runs"] == 2
    assert payload["config"]["runs"] == 2
