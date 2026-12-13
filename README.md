# 台股 AI Agent（Python）

這是一個可在本機執行的**唯讀台股研究 Agent**，把使用者問題先交給可檢查的工具路由，再把結構化資料交給 LLM 綜合成繁體中文 Markdown 報告。

## 系統架構

```mermaid
flowchart TD
    B[瀏覽器首頁<br/>GET /] --> W[Flask app factory<br/>app/api]
    B --> A[POST /analyze<br/>JSON API]
    A --> P[ToolPlanner<br/>判斷需要哪些資料]
    P --> PR[股價 Tool<br/>Yahoo Finance / yfinance]
    P --> TA[技術分析 Tool<br/>SMA EMA RSI MACD]
    P --> FU[基本面 Tool<br/>公司摘要與估值欄位]
    P --> NE[新聞搜尋 Tool<br/>近期新聞清單]
    P --> DB[資料庫 Tool<br/>SQLite 快照與歷史分析]
    PR --> E[AnalysisBundle<br/>結構化證據]
    TA --> E
    FU --> E
    NE --> E
    DB --> E
    E --> L[LLMAnalyzer<br/>OpenAI-compatible API<br/>或本地模板]
    L --> R[Markdown 研究報告]
    R --> B
    H[GET /healthz] --> W
    C[CLI: python -m app] --> P
```

## 分層結構

程式碼依「由內而外」分成四層，`tests/test_architecture.py` 會檢查相依方向，違反就讓測試失敗。

| 層 | 目錄 | 職責 | 可以依賴 |
|---|---|---|---|
| Domain | `app/domain/` | 資料契約、代號正規化、技術指標、報告模板 | 只依賴標準函式庫與 pandas／numpy |
| Application | `app/application/` | 工具路由、分析流程、工具封裝 | domain 與 `ports.py` 的介面 |
| Infrastructure | `app/infrastructure/` | yfinance、SQLite、OpenAI、TWSE／RSS 等 adapter | domain 與第三方套件 |
| API | `app/api/` | Flask app factory、Blueprint、錯誤處理、request_id | application 與 infrastructure（僅在組合根接線） |

```text
app/
  api/              Flask app factory、health／analyze Blueprint、錯誤處理
  application/      agent.py（流程編排）、planner.py（路由）、tools.py、ports.py
  domain/           models.py、symbols.py、indicators.py、report.py
  infrastructure/   market.py（yfinance／mock）、database.py、llm.py、news.py
  config.py         環境變數設定
  main.py           CLI 組合根
```


## 新聞來源與降級

Yahoo 的個股新聞端點常對資料中心 IP 限流（W1 量測時 20 次全部失敗），因此新聞改成三層鏈，任一層有資料就回傳，並在 `bundle.sections.news.data` 留下 `attempts`、`fallback_used` 與每筆的 `scope`。

| 順序 | 來源 | 範圍 | 說明 |
|---|---|---|---|
| 1 | Yahoo Finance（yfinance） | 個股 | 原有的個股新聞，最完整但最不穩定 |
| 2 | TWSE 公開資訊 | 個股 | 除權息公告與交易所消息，依代號與公司名過濾，官方資料 |
| 3 | Yahoo 台灣股市 RSS | 市場 | 前兩層都沒有資料時的市場層級新聞，報告會標示 `scope: market` |

`NEWS_FALLBACK=false` 可關閉第 2、3 層；使用 Mock provider（測試、bench）時永遠只走第 1 層，不會連網。

## 已實作功能

- 支援上市與上櫃代號：`2330` 會正規化為 `2330.TW`；`6488.TWO` 可直接使用。
- 以問題關鍵字路由工具：價格為必選；一般分析會自動加入技術面、基本面與新聞；只問股價時會跳過其他工具。
- 技術指標採透明公式：SMA(20/60/120)、EMA(12/26)、Wilder RSI(14)、MACD(12,26,9)、布林通道(20,2)。
- 每個工具回傳 `status / data / source / retrieved_at / data_as_of`，資料不足不補 0。
- SQLite 保存分析歷史與行情快照，方便後續加入比較或回顧功能。
- LLM 可選：CLI 可使用 `OPENAI_API_KEY` 環境變數；網頁介面則可在每次分析時輸入金鑰。沒有金鑰時自動使用本地模板，不會讓整個流程失效。
- 報告會列出資料缺口、來源、風險與 `Important Notice`。
- 僅做研究與分析；不連接券商、不讀取帳戶、不下單、不改單、不撤單。
- `render.yaml` 已固定 Build Command、Start Command、Health Check 與基本環境變數。

## 安裝

```bash
cd taiwan-stock-agent-render
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

CLI 可由執行環境注入 `OPENAI_API_KEY` 與 `OPENAI_API_BASE`；Render 網頁介面不必保存 `OPENAI_API_KEY`，使用者可在每次分析時輸入。任何情況都不要把真正金鑰寫入程式碼或 Git。

## 開發工具與品質檢查

開發環境需要額外的靜態分析工具，`make install` 會一併安裝：

```bash
make install        # 建立 .venv 並安裝 requirements-dev.txt
source .venv/bin/activate
make lint           # ruff
make typecheck      # mypy
make cov            # pytest + 覆蓋率（fail-under 70%）
make bench          # 20 次 Mock 基準測試，輸出 bench/baseline.json
make precommit      # 在全部檔案上跑 pre-commit
```

`pre-commit install` 只需執行一次，之後每次 commit 會自動跑 ruff、mypy 與基本檔案檢查。ruff 與 mypy 的設定集中在 `pyproject.toml`，CI 與本機共用同一套規則。

## 效能與成本基線

`bench/run_benchmark.py` 量測每次分析的延遲、外部呼叫次數、prompt tokens 與錯誤率，完整方法與發現見 [`docs/baseline.md`](docs/baseline.md)。

| 指標 | Mock（離線） | yfinance（真實網路） |
|---|---:|---:|
| P50 延遲 | 0.007 秒 | 5.825 秒 |
| P95 延遲 | 0.011 秒 | 7.359 秒 |
| 每次外部呼叫 | 4.00 次 | 4.00 次 |
| 每次 prompt 估算 tokens | 2,186 | 2,908 |
| 區塊失敗率 | 0% | 20%（新聞來源被 Yahoo 限流） |

重跑：`make bench`（離線、可重現）或 `make bench-real`（需要網路）。

## 執行

### 使用即時資料來源

```bash
python -m app 2330 \
  --question "請分析台積電的技術面、基本面與近期新聞"
```

### 不呼叫 LLM，只用本地報告模板

```bash
python -m app 2330 --no-llm
```

### 使用假資料驗證整條流程

```bash
python -m app 2330 --mock --no-llm
```

### 輸出 JSON

```bash
python -m app 2330 --mock --no-llm --json > result.json
```

### 使用瀏覽器網頁介面

Render 部署版本提供 Flask 網頁首頁。啟動 Web Service 後，直接開啟服務網址即可看到股票代號輸入框、研究問題輸入框與排版好的 Markdown 報告。

```bash
STOCK_DATA_PROVIDER=mock USE_LLM=false gunicorn --bind 0.0.0.0:10000 "app.api:create_app()"
```

在**同一台本機**開啟 <http://127.0.0.1:10000/>。如果服務跑在 Render、Manus Sandbox 或其他遠端機器，`127.0.0.1` 只會指向你目前使用瀏覽器的那台機器，請改開遠端服務提供的公開網址。

Render 的 **Start Command** 必須使用平台提供的 `$PORT`：

```bash
gunicorn --bind 0.0.0.0:$PORT "app.api:create_app()"
```

Repository 根目錄已包含 `render.yaml`，也可以在 Render 選擇 **New → Blueprint**，直接使用這份部署設定。預設使用 Free plan，避免未經確認產生費用；若要 24/7 不休眠，請在 Render Dashboard 將服務方案改成付費 instance。

### Flask API 使用方式

健康檢查：

```bash
curl http://127.0.0.1:10000/healthz
```

分析 API：

```bash
curl -X POST http://127.0.0.1:10000/analyze \
  -H "Content-Type: application/json" \
  -d '{"symbol":"2330","question":"請分析技術面、基本面與近期新聞","openai_api_key":""}'
```

`POST /analyze` 會回傳 `report`、`analysis_id`、`bundle`、各工具狀態與資料缺口。瀏覽器首頁會以 `fetch('/analyze')` 呼叫相同 API，再把 Markdown 報告排版顯示。`openai_api_key` 只供該次請求使用，請只在你信任的 HTTPS 服務網址輸入。

如果本機頁面無法開啟，先檢查服務是否真的監聽 10000 port：

```bash
ss -lntp | grep 10000
curl -v http://127.0.0.1:10000/healthz
```

### Dark Mode

首頁右上角提供「深色」切換按鈕。主題會：

- 優先跟隨作業系統的 `prefers-color-scheme`。
- 記住使用者在瀏覽器的選擇，下次開啟仍會保留。
- 同步套用到輸入框、報告卡片、Tool 折疊區塊、狀態徽章與背景。

## 環境變數

| 變數 | 預設 | 說明 |
|---|---:|---|
| `OPENAI_API_KEY` | 空 | CLI 的 LLM API 金鑰；網頁介面改為每次輸入，Render 可留空 |
| `OPENAI_API_BASE` | 空 | OpenAI-compatible API Base URL |
| `LLM_MODEL` | `gpt-5-mini` | 綜合分析模型；可改成環境可用的模型 |
| `USE_LLM` | `true` | 沒有單次輸入金鑰時是否啟用環境 LLM；網頁輸入金鑰會啟用該次分析 |
| `STOCK_AGENT_DB` | `data/agent.db` | SQLite 路徑 |
| `NEWS_LIMIT` | `8` | 最多保留的新聞數 |
| `MAX_QUESTION_CHARS` | `500` | 問題長度上限 |
| `MAX_API_KEY_CHARS` | `400` | 單次輸入 API key 的長度上限 |
| `NEWS_FALLBACK` | `true` | 新聞是否啟用 TWSE／RSS 降級鏈 |

## 永久網站的部署選擇

「永久網站」可以分成固定網址與 24/7 常駐兩個層次：

| 方案 | 網址 | 服務狀態 | 資料保存 | 成本／注意事項 |
|---|---|---|---|---|
| Render Free | 固定 `onrender.com` 網址 | 閒置後休眠，請求時喚醒 | 本機 SQLite 不保證永久保存 | 適合展示與測試，無需付費 |
| Render 付費 Web Service | 固定 `onrender.com` 或自訂網域 | 可維持常駐 | 仍建議使用外部 PostgreSQL | 需在 Render 自行選擇付費方案；本專案不代為購買 |
| 外部資料庫＋Render | 固定網址 | 依 Web Service 方案 | PostgreSQL 等外部資料庫可持久保存 | 適合正式使用，需另外設定資料庫與密鑰 |

本次已完成可重現的 Render 部署設定，但不會替你啟用付費方案或輸入付款資料。若只需要網址長期存在，Free plan 已足夠；若要求全天候即時可用，請在 Render Dashboard 自行升級 Web Service。

## 測試

```bash
python -m pytest -q tests/test_technical.py   # 技術指標
python -m pytest -q                           # 完整測試套件
```

測試全部離線執行，不需要網路、API 金鑰或 `OPENAI_API_KEY`，任何人都可以在本機重現。

### SMA20 的可重現預期值

`tests/test_technical.py` 使用一份固定資料：日期自 `2024-01-01` 起逐日遞增，收盤價為 `1`～`40`，共 40 筆。SMA 只使用當下與過去的資料，因此每個數值都可以手算核對。

| 測試案例 | 預期結果 |
| --- | --- |
| 收盤價 `1`～`40`、週期 20 | 前 19 筆為 `NaN`（暖機期不足一個視窗），第 20 筆為 `10.5`（`1`～`20` 的平均），第 40 筆為 `30.5`（`21`～`40` 的平均） |
| 僅有 19 筆資料 | 全部 SMA20 為 `NaN` |
| 最新 20 筆中有一筆 `NaN` | 最新 SMA20 為 `NaN`；不含缺值的視窗仍保留原值 |
| 週期為 `0` 或 `-1` | 拋出 `ValueError` |
| 在原資料後追加極大收盤價 | 原有 40 個日期的 SMA20 完全不變，確認計算沒有用到未來資料 |
| 40 筆資料送入 `calculate_indicators()` | `indicators["sma20"]` 約為 `30.5`，與直接呼叫 `sma(close, 20)` 的結果一致 |

這份固定資料之後可直接餵給 matplotlib 的收盤價與 SMA20 圖，用來核對圖線上的日期與數值是否與計算結果一致。

## 資料與限制

- yfinance 是研究級的 Yahoo Finance 介面，資料可能延遲、缺漏或受供應商欄位定義影響；估值關鍵數字請回到公司公告、財報與交易所資料核對。
- 日線技術分析使用完成的歷史 K 線；不把缺失值補成 0，也不把技術指標當成保證。
- 新聞標題僅是事件線索，不能代替閱讀原文、公司公告或法說資料。
- 這個專案不提供交易執行能力；若未來擴充監控或排程，也只能產生研究報告或通知，不能產生交易副作用。
目前已整理成可由 Render 持續部署的 Flask Web Service；GitHub `main` 分支更新後可自動重新部署。
