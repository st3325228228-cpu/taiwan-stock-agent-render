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

### Changed

- `app/main.py` 直接匯入 `python-dotenv`，移除多餘的匯入保護
- `AnalysisStore.save_analysis()` 對缺少 `lastrowid` 的情況明確拋錯

### Fixed

- 修正 4 個 ruff 與 3 個 mypy 既有的靜態檢查問題（不影響執行行為）

## [0.1.0] - 2026-11-30

### Added

- 唯讀台股研究 Agent：工具路由、技術指標、基本面、新聞、SQLite 與 Flask API
- Render 部署設定與測試套件
