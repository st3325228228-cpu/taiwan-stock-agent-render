# 台股 AI Agent：部署到 Render 免費方案

## 先講結論

你提供的程式目前是**命令列（CLI）程式**：

```bash
python -m app 2330 --question "請分析台積電的技術面、基本面與近期新聞"
```

它沒有 HTTP Web Server，因此**不能把原始 `app.zip` 直接當成 Render Web Service 部署**；Render 會因為找不到監聽中的 HTTP port 而部署失敗。

我已準備一份可部署版本：

- 保留原本的 `python -m app ...` CLI。
- 新增 `web.py`，提供網頁首頁、`/healthz` 與 `POST /analyze` API。
- 新增 `templates/index.html`、`static/styles.css` 與 `static/app.js`，提供輸入框、載入狀態、錯誤提示與報告排版。
- 加入 Flask 與 Gunicorn。
- 預設 `USE_LLM=false`，避免你不小心產生 LLM API 費用。

> Render 的免費主機適合練習、展示與個人專案，不適合正式生產服務。這個專案只做唯讀研究，不會連接券商或下單。固定網址與 24/7 不休眠是兩件事：Free plan 有固定網址但會休眠；全天候服務需要在 Render 自行選擇付費 instance。

---

## 一、先下載／解壓可部署版本

使用我提供的 `render-deploy` 資料夾，資料夾最上層應該看到：

```text
render-deploy/
├── app/
├── tests/
├── web.py
├── requirements.txt
├── pyproject.toml
├── render.yaml
├── .env.example
├── .gitignore
└── README.md
```

**重要：** `app/` 和 `tests/` 必須位於 Git Repository 根目錄下，不要變成：

```text
render-deploy/app/app/      # 錯誤的多一層目錄
```

---

## 二、在本機先測試

請在 `render-deploy` 目錄執行：

### 1. 建立虛擬環境與安裝套件

```bash
python3 -m venv .venv
source .venv/bin/activate       # Windows PowerShell：.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 2. 執行測試

```bash
pytest
```

預期會看到 4 個測試通過。

### 3. 先用假資料跑 CLI

這一步不需要 Yahoo Finance 網路，也不會呼叫 LLM：

```bash
STOCK_DATA_PROVIDER=mock USE_LLM=false python -m app 2330 --mock --no-llm
```

Windows PowerShell：

```powershell
$env:STOCK_DATA_PROVIDER="mock"
$env:USE_LLM="false"
python -m app 2330 --mock --no-llm
```

### 4. 本機啟動 HTTP API

```bash
STOCK_DATA_PROVIDER=mock USE_LLM=false gunicorn --bind 0.0.0.0:10000 "app.api:create_app()"
```

另一個終端測試：

```bash
curl http://127.0.0.1:10000/healthz
```

預期：

```json
{"status":"ok"}
```

測試分析 API：

```bash
curl -X POST http://127.0.0.1:10000/analyze \\
  -H "Content-Type: application/json" \\
  -d '{"symbol":"2330","question":"只看股價"}'
```

如果瀏覽器與 Gunicorn 在**同一台機器**，可以直接開啟：

```text
http://127.0.0.1:10000/
```

你會看到股票代號輸入框與研究問題輸入框。按下「開始分析」後，網頁會在背景呼叫同一個服務的 `POST /analyze`，並將回傳的 Markdown 報告排版顯示。

如果 Gunicorn 跑在 Manus Sandbox、遠端 VM 或其他遠端環境，瀏覽器中的 `127.0.0.1` 會指向瀏覽器自己的電腦，不是遠端服務；此時要開啟該環境提供的公開 URL。Render 部署則直接開啟 Render 顯示的 `https://<service-name>.onrender.com/`。

若本機仍然無法開啟，先檢查：

```bash
ss -lntp | grep 10000
curl -v http://127.0.0.1:10000/healthz
```

如果 `curl` 也失敗，代表服務沒有成功啟動或沒有監聽 10000 port，請查看 Gunicorn 的錯誤輸出。

若以上成功，才進入 Render 部署。

---

## 三、放到 GitHub

Render 需要從 Git Repository 讀取程式。建議建立一個**Private Repository**。

### 方法 A：GitHub 網頁

1. 到 [GitHub New Repository](https://github.com/new)。
2. 建立一個 Private Repository，例如 `taiwan-stock-agent-render`。
3. 上傳 `render-deploy` 裡的**所有內容**，不是上傳 `render-deploy` 這一層資料夾。
4. 確認 GitHub 頁面能直接看到 `app/`、`web.py`、`requirements.txt`。

### 方法 B：命令列

在 `render-deploy` 目錄執行：

```bash
git init
git branch -M main
git add app tests web.py requirements.txt pyproject.toml .env.example .gitignore README.md
git commit -m "prepare Render deployment"
gh repo create taiwan-stock-agent-render --private --source=. --remote=origin --push
```

如果你已經有自己的 GitHub Repository，改用：

```bash
git remote add origin https://github.com/你的帳號/你的Repository.git
git push -u origin main
```

### 金鑰安全檢查

- **不要**建立或上傳 `.env`。
- 可以上傳 `.env.example`，因為它不應該包含真正的金鑰。
- `.gitignore` 已經忽略 `.env` 與 SQLite 資料庫。
- 如果曾把真正的 `OPENAI_API_KEY` 提交到 Git，請立即到提供者後台撤銷並重新產生，不要只刪除檔案。

---

## 四、在 Render 建立 Web Service

官方入口：[Render Dashboard](https://dashboard.render.com/)

### 方案 A：使用 Blueprint（推薦）

Repository 根目錄已包含 `render.yaml`。在 Render Dashboard 選擇 **New → Blueprint**，選擇 `taiwan-stock-agent-render` Repository 與 `main` 分支，Render 會讀取這份設定建立服務。

### 方案 B：手動建立 Web Service

1. 登入 Render，連接 GitHub。
2. 點 **New → Web Service**。
3. 選擇你的 `taiwan-stock-agent-render` Repository。
4. 設定：

| Render 欄位 | 填入值 |
|---|---|
| **Name** | `taiwan-stock-agent` 或你喜歡的名稱 |
| **Branch** | `main` |
| **Language / Runtime** | `Python 3`（若介面顯示 Python 即可） |
| **Build Command** | `pip install -r requirements.txt` |
| **Start Command** | `gunicorn --bind 0.0.0.0:$PORT "app.api:create_app()"` |
| **Instance Type / Plan** | `Free` |
| **Health Check Path** | `/healthz`（如果介面提供此欄位） |

`0.0.0.0` 和 `$PORT` 很重要。Render 官方要求 Web Service 在 `0.0.0.0` 監聽，並建議使用平台提供的 `PORT` 環境變數。

Free plan 會讓閒置服務休眠，但網址仍然保留；如果要求 24/7 不休眠，請在 Render Dashboard 自行選擇付費 instance。本專案不會替使用者購買方案或輸入付款資料。

---

## 五、設定 Environment Variables

在 Render 的 **Environment → Environment Variables** 加入：

| Key | Value | 建議 |
|---|---|---|
| `USE_LLM` | `false` | 第一次部署先用這個，避免 API 費用 |
| `STOCK_DATA_PROVIDER` | `yfinance` | 使用 Yahoo Finance 研究資料 |
| `STOCK_AGENT_DB` | `data/agent.db` | 只適合短期暫存 |
| `NEWS_LIMIT` | `8` | 新聞最多取 8 筆 |

第一次部署**不要填** `OPENAI_API_KEY`。

這個專案即使沒有金鑰，也會使用內建的本地 Markdown 報告模板；因此可以先確認免費部署和行情資料流程都正常。

### 網頁介面使用 LLM：每次分析輸入

這個版本不需要把 `OPENAI_API_KEY` 放進 Render。保留 `USE_LLM=false` 即可；當你在網頁的 **OpenAI API Key（本次使用）** 欄位輸入金鑰並送出時，該次請求會啟用 LLM。

- 金鑰只隨該次 HTTPS 請求傳送給你的 Render 服務。
- 不會放進 `AnalysisRequest`、研究報告或 SQLite。
- 前端在請求成功或失敗後會清空金鑰輸入欄。
- 不要在不信任的網址輸入金鑰；這個流程假設你使用的是自己的 Render 服務。
- Render 免費不代表 LLM API 免費，請在 OpenAI 後台設定用量上限。

只有使用 OpenAI-compatible 供應商時，才需要在 Render 設定：

| Key | Value |
|---|---|
| `OPENAI_API_BASE` | 供應商的 Base URL |
| `LLM_MODEL` | 供應商實際提供的模型名稱 |

按 **Create Web Service**，等待 Build 與 Deploy 完成。

---

## 六、部署後測試

Render 完成後會給你一個類似以下的網址：

```text
https://taiwan-stock-agent-xxxx.onrender.com
```

### 0. 一鍵檢查（建議先跑）

```bash
scripts/verify_deploy.sh https://taiwan-stock-agent-xxxx.onrender.com
```

這支腳本依序確認 `/healthz`、`/health`（別名）、首頁與 `POST /analyze` 的錯誤契約，全部離線安全：最後一項用空的 JSON 觸發 400，不會真的去抓行情或呼叫 LLM。輸出 `all checks passed` 才代表這次部署的入口與錯誤格式都正確。

如果回的是 `404`，代表 Render 上跑的還是舊版程式或別的服務，請到 Render 的服務頁按 **Manual Deploy → Deploy latest commit**；若 `render.yaml` 的 Blueprint 沒有連到這個 repo，改用 **New → Blueprint** 重新指向 `st3325228228-cpu/taiwan-stock-agent-render` 的 `main`。

### 1. Health Check

```bash
curl https://taiwan-stock-agent-xxxx.onrender.com/healthz
```

預期：

```json
{"status":"ok"}
```

### 2. 分析一檔股票

```bash
curl -X POST https://taiwan-stock-agent-xxxx.onrender.com/analyze \\
  -H "Content-Type: application/json" \\
  -d '{"symbol":"2330","question":"請分析價格、技術面與近期新聞"}'
```

回應會是 JSON，主要欄位包括：

- `report`：繁體中文 Markdown 報告
- `bundle`：結構化資料、來源與資料缺口
- `analysis_id`：SQLite 中的暫存分析 ID

若使用原始 API 而不是網頁，可以在**每次請求**加入 `openai_api_key`；但不要把真正金鑰直接寫在會留下 shell history 的指令中，建議使用網頁輸入框：

```json
{
  "symbol": "2330",
  "question": "請分析價格、技術面與近期新聞",
  "openai_api_key": "本次輸入的金鑰"
}
```

直接在瀏覽器開啟根網址會看到網頁前端，可以輸入代號後開始分析。若要從其他程式呼叫，原本的 `POST /analyze` JSON API 仍然可用；`/healthz` 則可用來做 Render 健康檢查。

---

## 七、免費方案的三個限制

### 1. 閒置會休眠

Render 免費 Web Service 閒置 15 分鐘後會停止；下一次收到請求時會喚醒，通常需要約 1 分鐘。第一次測試看到等待頁是正常現象。

### 2. SQLite 不保證保存

Render 免費服務的本機檔案系統是暫時的。服務重啟、重新部署或休眠時，`data/agent.db` 可能消失。因此：

- `analysis_id` 只是短期暫存用途。
- 不要把 Render 上的 SQLite 當正式備份。
- 需要長期保存時，再改成外部資料庫；Render 的免費 PostgreSQL 也有官方列出的 30 天期限，不能當永久免費備份。

### 3. 不是正式生產環境

Render 官方把 Free instance 定位為測試、興趣專案與預覽用途；資源是 0.1 CPU / 512 MB RAM，且有每月免費 instance hours、頻寬與建置用量限制。

---

## 八、常見錯誤排除

### `No open ports detected`

確認 Start Command 完全是：

```bash
gunicorn --bind 0.0.0.0:$PORT "app.api:create_app()"
```

不要使用原本的：

```bash
python -m app 2330
```

後者是一次性 CLI，執行完會結束，也不會監聽 HTTP port。

### `ModuleNotFoundError: No module named 'app'`

確認 Repository 根目錄直接包含 `app/`，而不是多包一層目錄；同時確認 Render 的 **Root Directory** 留空。

### `ModuleNotFoundError: No module named 'flask'`

確認 `requirements.txt` 已包含：

```text
flask>=3.0,<4
gunicorn>=23,<24
```

並按 Render 的 **Manual Deploy → Deploy latest commit** 重新部署。

### API 回傳 `analysis failed`

先檢查 Render Logs。常見原因：

- `yfinance` 暫時取不到資料或被上游限制。
- 股票代號不正確；上市通常用 `2330`，上櫃可用 `6488.TWO`。
- 把 `USE_LLM` 設成 `true`，但模型名稱或 API 設定不正確。
- 免費服務正在喚醒，稍等後再試。

若要分辨是不是行情網路問題，可在本機先用：

```bash
STOCK_DATA_PROVIDER=mock USE_LLM=false gunicorn --bind 0.0.0.0:10000 "app.api:create_app()"
```

### 金鑰或費用疑慮

把 Render 上的 `USE_LLM` 設成 `false`，並移除不需要的 `OPENAI_API_KEY`。本專案沒有金鑰時仍可產生本地模板報告。

---

## 官方參考

- [Render：免費部署與限制](https://render.com/docs/free)
- [Render：Web Services](https://render.com/docs/web-services)
- [Render：首次部署](https://render.com/docs/your-first-deploy)
