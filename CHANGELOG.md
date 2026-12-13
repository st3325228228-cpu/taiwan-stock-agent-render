# Changelog

格式參考 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號依 [Semantic Versioning](https://semver.org/lang/zh-TW/)。

## [Unreleased]

### Added

- W1：`bench/run_benchmark.py` 與 `bench/instrumentation.py`，量測延遲、外部呼叫、tokens 與錯誤率
- W1：`docs/baseline.md` 記錄量測方法、環境、結果與五個發現
- W1：`Makefile`、`requirements-dev.txt`、`.pre-commit-config.yaml`
- W1：`pyproject.toml` 加入 ruff、mypy、pytest-cov 設定
- W1：`.github/PULL_REQUEST_TEMPLATE.md` 與 `docs/weekly/W1.md`
- `LLMAnalyzer` 記錄 `last_prompt_chars` 與 `last_usage`，作為成本觀測基礎
- W2：四層架構（domain／application／infrastructure／api）與 `tests/test_architecture.py`
- W2：`app/application/ports.py`（MarketDataProvider、ReportGenerator、AnalysisRepository、NewsSource）
- W2：Flask app factory、Blueprint、`ErrorCode`／`ApiError` 與 `request_id` 中介層
- W2：新聞三層降級鏈（Yahoo → TWSE → Yahoo 台灣 RSS）與 `NEWS_FALLBACK` 開關
- W2：`bench/run_benchmark.py --news-fallback`

### Changed

- `app/main.py` 直接匯入 `python-dotenv`，移除多餘的匯入保護
- `web.py` 改為 `app.api:create_app()` 的 WSGI shim；`render.yaml` Start Command 更新
- 錯誤回應統一為 `{error, code, request_id}`，並回傳 `X-Request-ID` header
- `AnalysisStore.save_analysis()` 對缺少 `lastrowid` 的情況明確拋錯

### Fixed

- 修正 4 個 ruff 與 3 個 mypy 既有的靜態檢查問題（不影響執行行為）

## [0.1.0] - 2026-11-30

### Added

- 唯讀台股研究 Agent：工具路由、技術指標、基本面、新聞、SQLite 與 Flask API
- Render 部署設定與測試套件
