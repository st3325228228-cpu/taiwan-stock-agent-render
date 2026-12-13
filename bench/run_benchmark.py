"""Reproducible baseline for latency, provider calls, tokens and error rate.

Usage:
    python -m bench.run_benchmark --mode mock --runs 20 --out bench/baseline.json
    python -m bench.run_benchmark --mode yfinance --runs 20   # needs network

Mock mode is deterministic and offline, so `make bench` produces the same table
on any machine. yfinance mode measures the real network path and is therefore
environment dependent; it is reported separately in docs/baseline.md.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from app.application.agent import StockAgent
from app.config import Settings
from app.domain.models import AnalysisRequest
from app.infrastructure.database import AnalysisStore
from app.infrastructure.llm import LLMAnalyzer
from app.infrastructure.market import MockDataProvider, YFinanceProvider
from app.infrastructure.news import build_news_source
from bench.instrumentation import CountingLLM, CountingProvider

DEFAULT_QUESTION = "請綜合分析這檔股票的價格、技術面、基本面與近期新聞。"
SCHEMA_VERSION = 1


@dataclass
class RunRecord:
    """One measured analysis run."""

    run: int
    status: str
    latency_s: float
    provider_calls: int
    provider_failures: int
    llm_calls: int
    prompt_chars: int
    prompt_tokens_estimated: int
    usage_tokens: int
    failed_sections: int
    data_gaps: int
    sections: dict[str, str] = field(default_factory=dict)
    error: str | None = None


def percentile(values: list[float], q: float) -> float:
    """Linear-interpolated percentile, matching numpy's default definition."""
    if not values:
        return 0.0
    return float(np.percentile(values, q))


def summarize(records: list[RunRecord]) -> dict[str, Any]:
    """Aggregate run records into the five baseline numbers plus latency shape."""
    latencies = [record.latency_s for record in records]
    errors = [record for record in records if record.status != "ok"]
    ok = [record for record in records if record.status == "ok"]
    runs = len(records) or 1
    return {
        "runs": len(records),
        "ok_runs": len(ok),
        "error_rate": round(len(errors) / runs, 4),
        "latency_p50_s": round(percentile(latencies, 50), 4),
        "latency_p95_s": round(percentile(latencies, 95), 4),
        "latency_mean_s": round(sum(latencies) / runs, 4),
        "latency_min_s": round(min(latencies, default=0.0), 4),
        "latency_max_s": round(max(latencies, default=0.0), 4),
        "provider_calls_mean": round(sum(r.provider_calls for r in records) / runs, 2),
        "provider_calls_total": sum(r.provider_calls for r in records),
        "provider_failures_total": sum(r.provider_failures for r in records),
        "llm_calls_mean": round(sum(r.llm_calls for r in records) / runs, 2),
        "prompt_tokens_estimated_mean": round(
            sum(r.prompt_tokens_estimated for r in records) / runs, 1
        ),
        "usage_tokens_total": sum(r.usage_tokens for r in records),
        "failed_sections_total": sum(r.failed_sections for r in records),
        "data_gaps_total": sum(r.data_gaps for r in records),
        "section_failure_rate": round(
            sum(r.failed_sections for r in records)
            / max(1, sum(len(r.sections) for r in records)),
            4,
        ),
    }


def _git_commit() -> dict[str, Any]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return {"commit": "unknown", "dirty": None}
    # Writing bench/baseline*.json during the run must not mark the tree dirty,
    # otherwise every measurement would claim it was taken on modified code.
    dirty_paths = [
        line
        for line in dirty.splitlines()
        if "bench/baseline" not in line
    ]
    return {"commit": commit, "dirty": bool(dirty_paths)}


def build_provider(mode: str) -> Any:
    if mode == "mock":
        return MockDataProvider()
    return YFinanceProvider()


def run_once(
    run_index: int,
    provider: Any,
    store: AnalysisStore,
    llm: Any,
    request: AnalysisRequest,
    news_source: Any = None,
) -> RunRecord:
    """Execute one full analysis and record every measurable side effect."""
    started = time.perf_counter()
    status = "ok"
    error: str | None = None
    sections: dict[str, str] = {}
    failed_sections = 0
    gaps = 0
    try:
        agent = StockAgent(provider, store, llm, news_limit=8, news_source=news_source)
        response = agent.analyze(request)
        sections = {
            name: str(section.get("status", "unknown"))
            for name, section in response.bundle.sections.items()
        }
        failed_sections = sum(1 for value in sections.values() if value == "failed")
        gaps = len(response.bundle.data_gaps)
    except Exception as exc:  # the benchmark records failures instead of aborting
        status = "error"
        error = f"{type(exc).__name__}: {exc}"
    latency = time.perf_counter() - started

    provider_stats = provider.snapshot()
    llm_stats = llm.snapshot()
    return RunRecord(
        run=run_index,
        status=status,
        latency_s=round(latency, 4),
        provider_calls=provider_stats["total_calls"],
        provider_failures=provider_stats["total_failures"],
        llm_calls=llm_stats["calls"],
        prompt_chars=llm_stats["prompt_chars"],
        prompt_tokens_estimated=llm_stats["prompt_tokens_estimated"],
        usage_tokens=llm_stats["usage_tokens"],
        failed_sections=failed_sections,
        data_gaps=gaps,
        sections=sections,
        error=error,
    )


def benchmark(
    mode: str,
    runs: int,
    symbol: str,
    question: str,
    use_llm: bool,
    warmup: int = 1,
    news_fallback: bool = False,
) -> dict[str, Any]:
    """Run `runs` measured analyses plus optional warm-up runs (not counted)."""
    if runs < 1:
        raise ValueError("runs must be at least 1")
    settings = Settings.from_env()
    request = AnalysisRequest(symbol=symbol, question=question)

    with tempfile.TemporaryDirectory(prefix="stock-bench-") as tmp:
        store = AnalysisStore(str(Path(tmp) / "bench.db"))

        def make_llm() -> Any:
            analyzer = LLMAnalyzer(
                model=settings.llm_model,
                enabled=use_llm,
                api_key=None if use_llm else "",
                timeout=settings.llm_timeout,
                reasoning_effort=settings.llm_reasoning_effort,
            )
            return CountingLLM(analyzer)

        def make_news_source(provider: Any) -> Any:
            if not news_fallback:
                return None
            return build_news_source(provider, fallback=True)

        for _ in range(warmup):
            warm_provider = CountingProvider(build_provider(mode))
            run_once(
                0,
                warm_provider,
                store,
                make_llm(),
                request,
                make_news_source(warm_provider),
            )

        records = []
        for index in range(1, runs + 1):
            run_provider = CountingProvider(build_provider(mode))
            records.append(
                run_once(
                    index,
                    run_provider,
                    store,
                    make_llm(),
                    request,
                    make_news_source(run_provider),
                )
            )

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git": _git_commit(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
        },
        "config": {
            "mode": mode,
            "runs": runs,
            "warmup": warmup,
            "symbol": symbol,
            "question": question,
            "llm_enabled": use_llm,
            "news_fallback": news_fallback,
            "model": settings.llm_model,
        },
        "summary": summarize(records),
        "runs": [asdict(record) for record in records],
    }


def format_table(result: dict[str, Any]) -> str:
    """Render the same five numbers a reviewer will look for in the README."""
    summary = result["summary"]
    config = result["config"]
    rows = [
        ("模式", f"{config['mode']}（{config['runs']} 次，暖機 {config['warmup']} 次）"),
        ("新聞 fallback", "開" if config.get("news_fallback") else "關"),
        ("錯誤率", f"{summary['error_rate'] * 100:.1f}%"),
        ("P50 延遲", f"{summary['latency_p50_s']:.3f} 秒"),
        ("P95 延遲", f"{summary['latency_p95_s']:.3f} 秒"),
        ("每次外部呼叫", f"{summary['provider_calls_mean']:.2f} 次"),
        ("每次 prompt 估算 tokens", f"{summary['prompt_tokens_estimated_mean']:.0f}"),
        ("區塊失敗率", f"{summary['section_failure_rate'] * 100:.1f}%"),
        ("資料缺口合計", f"{summary['data_gaps_total']}"),
    ]

    lines = ["| 指標 | 值 |", "|---|---|"]
    lines += [f"| {label} | {value} |" for label, value in rows]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="台股 AI Agent 基準測試")
    parser.add_argument("--mode", choices=["mock", "yfinance"], default="mock")
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--symbol", default="2330")
    parser.add_argument("--question", default=DEFAULT_QUESTION)
    parser.add_argument("--llm", action="store_true", help="啟用 LLM（需要 OPENAI_API_KEY）")
    parser.add_argument(
        "--news-fallback",
        action="store_true",
        help="新聞改走 TWSE／RSS fallback 鏈（W2）",
    )
    parser.add_argument("--out", type=Path, default=None, help="輸出 JSON 路徑")
    parser.add_argument("--quiet", action="store_true", help="只輸出 JSON，不印表格")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = benchmark(
        mode=args.mode,
        runs=args.runs,
        symbol=args.symbol,
        question=args.question,
        use_llm=args.llm,
        warmup=args.warmup,
        news_fallback=args.news_fallback,
    )
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")
    if not args.quiet:
        print(format_table(result))
        if args.out:
            print(f"\n已寫入 {args.out}", file=sys.stderr)
    return 0 if result["summary"]["error_rate"] < 0.5 else 1


if __name__ == "__main__":
    raise SystemExit(main())
